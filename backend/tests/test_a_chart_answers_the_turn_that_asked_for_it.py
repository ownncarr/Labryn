"""A chart may be measured from real rows and still answer the wrong question.

THE CASE, DRIVEN THROUGH THE LIVE ROUTE BEFORE THE FIX:

    turn 1  "bar chart of revenue by region"
    turn 2  "now headcount"
    reply   "Done - I measured `revenue` by `region` ... as a bar chart."

Every bar in that chart was real. It was grounded, rendered, correctly titled,
and about a column the user had stopped asking about one turn earlier. Grounded
and wrong is the expensive failure in this product, and a follow-up turn is
where it is cheapest to produce.

Two mechanisms, one shape. The route flattened the last five turns into a
single blob, so the turn just typed was indistinguishable from the four before
it; and the column resolver then returned the first match in DATASET order, so
which field a sentence "meant" depended on the order of the columns. Executed
at the commit before the fix, with columns `region, revenue, headcount`:

    first match in "headcount and revenue" -> revenue
    first match in "revenue and headcount" -> revenue

THE DISTRACTOR IS THE POINT. Every fixture here carries a second plausible
column that a resolver reading the conversation as one blob would return, and
that column is deliberately placed EARLIER in the dataset than the one the
current turn names. A fix that only reads the current turn passes; a fix that
reads the blob fails; a harness that returns the first dataset column passes
the second domain by luck and fails the first, which is why there are two.

GATE 2 - TWO DOMAINS SHARING NO VOCABULARY, neither spent in `ledgers/`:
PHILATELY (a perforation-gauge register) and SCRIPTORIUM (a vellum quire
register). Same operation, no shared noun, no shared column name, no shared
unit. Neither is a benchmark and neither is a dataset anyone ships.

NOTHING HERE TOUCHES THE PROMPT. No enum member, no `ACTION_SCHEMA` property,
no declared tool; `test_the_visualization_engine_costs_no_preamble` asserts the
alpha preamble at EQUALITY because headroom is 36 tokens.
"""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api.router import api_router
from app.engines import artifacts, visualization

#: The REAL fixture, imported rather than rebuilt: a local copy that omitted
#: the workspace block would pin a ceiling on a prompt no run ever pays for.
from tests.test_prompt_compression import (  # noqa: F401
    ALPHA_RUN_CEILING,
    alpha_reachable,
)


# ----------------------------------------------------------- the two domains

#: PHILATELY. `gauge_mm` is the DISTRACTOR: it sits before `sheet_count` in the
#: dataset, so a resolver walking the columns reaches it first however the
#: conversation is phrased.
PHILATELY = {
    "name": "perforations.csv",
    "columns": ["issue", "gauge_mm", "sheet_count"],
    "rows": [("Penny Red", 14.0, 240), ("Twopenny Blue", 15.5, 120),
             ("Halfpenny Rose", 12.0, 480)],
    "axis": "issue",
    "asked_first": "gauge_mm",
    "asked_second": "sheet_count",
}

#: SCRIPTORIUM. Same shape, reversed: here the column the FOLLOW-UP names is
#: the earlier one, so a harness that simply always returns the first dataset
#: column would pass one domain and fail the other.
SCRIPTORIUM = {
    "name": "quires.csv",
    "columns": ["quire", "folio_count", "ruling_lines"],
    "rows": [("Quire A", 8, 26), ("Quire B", 12, 24), ("Quire C", 16, 30)],
    "axis": "quire",
    "asked_first": "ruling_lines",
    "asked_second": "folio_count",
}

DOMAINS = [pytest.param(PHILATELY, id="philately"),
           pytest.param(SCRIPTORIUM, id="scriptorium")]


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-viz", name="viz")
    app = FastAPI()
    app.include_router(api_router)
    return TestClient(app)


def _stage(temp_workspace, domain):
    path = temp_workspace / "proj-viz" / "data" / domain["name"]
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [",".join(domain["columns"])]
    lines += [",".join(str(v) for v in r) for r in domain["rows"]]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    store.upsert_project(
        "proj-viz",
        dataset_path=str(path),
        dataset_profile={
            "fileName": domain["name"],
            "rowCount": len(domain["rows"]),
            "columnCount": len(domain["columns"]),
            # The TARGET is the distractor too: it is what the resolver falls
            # back to when it finds nothing, so a fix that merely stops reading
            # the blob and then falls through here would still be wrong.
            "targetCandidate": domain["asked_first"],
            "columns": [
                {"name": domain["columns"][0], "type": "text"},
                {"name": domain["columns"][1], "type": "numeric"},
                {"name": domain["columns"][2], "type": "numeric"},
            ],
        },
    )
    return path


def _chart(body):
    return next(a for a in body["artifacts"] if a["kind"] == "chart")


# --------------------------------------------- current explicit > prior explicit


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_followup_charts_the_column_this_turn_named(client, temp_workspace, domain):
    """THE CASE. The reply used to name the previous turn's column."""
    _stage(temp_workspace, domain)
    client.post("/api/projects/proj-viz/messages", json={
        "role": "user",
        "content": f"bar chart of {domain['asked_first']} by {domain['axis']}",
    })
    body = client.post("/api/projects/proj-viz/chat",
                       json={"message": f"now {domain['asked_second']}"}).json()

    assert _chart(body)["title"].lower().startswith(
        domain["asked_second"].replace("_", " ")), (
        f"the chart is titled for {domain['asked_first']}, which the user asked "
        f"about one turn ago and not now")
    assert domain["asked_second"] in body["reply"], body["reply"]
    assert domain["asked_first"] not in body["reply"], (
        "the reply asserts it measured the column the user moved on from")


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_prior_turn_still_supplies_what_this_turn_left_empty(
    client, temp_workspace, domain
):
    """The other half, and the half that makes a follow-up worth having.

    "as a line graph" names no column. The previous turn's column must still be
    there — a rule that simply forgot the conversation would pass the test
    above and make the product useless.
    """
    _stage(temp_workspace, domain)
    client.post("/api/projects/proj-viz/messages", json={
        "role": "user",
        "content": f"bar chart of {domain['asked_second']} by {domain['axis']}",
    })
    body = client.post("/api/projects/proj-viz/chat",
                       json={"message": "show it as a line graph instead"}).json()

    chart = _chart(body)
    assert chart["form"] == "line", "the form this turn named was not applied"
    assert chart["title"].lower().startswith(
        domain["asked_second"].replace("_", " ")), (
        "the column from the previous turn was dropped, not carried")


# ------------------------------------------------- the rule, without the route


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_precedence_rule_holds_on_its_own(domain):
    """`current explicit > prior explicit > inferred default`, all three levels."""
    names = domain["columns"]
    prior = f"bar chart of {domain['asked_first']} by {domain['axis']}"

    assert visualization.resolve_mention(
        f"now {domain['asked_second']}", prior, names,
    ) == (domain["asked_second"], visualization.CURRENT_EXPLICIT)

    assert visualization.resolve_mention(
        "as a line graph", prior, names,
    ) == (domain["asked_first"], visualization.PRIOR_EXPLICIT)

    assert visualization.resolve_mention("show me that", "", names) == (
        None, visualization.INFERRED_DEFAULT)


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_field_is_read_in_the_texts_order_not_the_datasets(domain):
    """The mechanism. Both orderings returned the same column before this."""
    names = domain["columns"]
    a, b = domain["asked_first"], domain["asked_second"]
    assert visualization.mentions_in_order(f"{a} and {b}", names) == [a, b]
    assert visualization.mentions_in_order(f"{b} and {a}", names) == [b, a]


def test_a_longer_field_name_wins_a_tie_rather_than_the_iteration_order():
    """`gross_folio_count` and `folio_count` start at the same offset.

    Without the tie-break the answer depends on which order the caller happened
    to pass the names in, which is the defect one layer down.
    """
    names = ["folio_count", "gross_folio_count"]
    assert visualization.first_mentioned(
        "chart the gross_folio_count", names) == "gross_folio_count"
    assert visualization.first_mentioned(
        "chart the gross_folio_count", list(reversed(names))) == "gross_folio_count"


# ------------------------------------------------------- form, the same rule


def test_a_named_form_beats_a_hinted_one_inside_a_single_turn():
    """`where` and `distribution` describe a shape; `bar chart` names a chart.

    Measured before the tiers existed, on the flat cascade:
        "a bar chart of sheets by issue where they were sold" -> geo-map
        "a line graph of the distribution of gauges"          -> histogram
    """
    assert visualization.resolve_form(
        "a bar chart of sheets by issue where they were sold",
    ) == ("grouped-bar", visualization.CURRENT_EXPLICIT)
    assert visualization.resolve_form(
        "a line graph of the distribution of gauges",
    ) == ("line", visualization.CURRENT_EXPLICIT)

    # The hints still work when nothing was NAMED, and they report themselves
    # as inference. A gate that stopped hinting would not have been improved.
    assert visualization.resolve_form("where were they sold") == (
        "geo-map", visualization.INFERRED_DEFAULT)
    assert visualization.resolve_form("the distribution of gauges") == (
        "histogram", visualization.INFERRED_DEFAULT)


def test_a_prior_style_survives_a_turn_that_asks_for_a_chart_without_naming_one():
    """`prior explicit > inferred default`, which was the half that was false.

    The old gate asked "does this turn contain any chart word", so a turn
    saying "chart" without saying WHICH discarded the previous style and
    returned the default.
    """
    prior = "show me a line graph of quires since 1340"
    assert visualization.resolve_form("now show me a chart of ruling lines", prior) == (
        "line", visualization.PRIOR_EXPLICIT)
    assert visualization.resolve_form("now make it a bar chart", prior) == (
        "grouped-bar", visualization.CURRENT_EXPLICIT)


# ------------------------------------------------------- the render contract


def _result_step(form):
    import json
    blocks = [
        {"measure": "count", "of": "folios", "by": "quire", "group": g, "value": v,
         "chart_form": form}
        for g, v in (("A", 8.0), ("B", 12.0))
    ]
    body = "\n".join(
        "<<<LABRYNN_RESULT>>>" + json.dumps(b) + "<<<END_LABRYNN_RESULT>>>"
        for b in blocks
    )
    return {"id": "s1", "type": "EXECUTION", "title": "t",
            "groundingKind": "result_block", "stdout": body}


@pytest.mark.parametrize("form", ["network", "timeline", "sankey"])
def test_a_form_nothing_can_draw_is_disclosed_and_not_guessed_at(form):
    """It still draws bars. It no longer pretends bars is what was asked for.

    Measured before this: `network`, `timeline` and `totally-made-up` all came
    back as `grouped-bar` with no note at all, so adding a seventh form and
    forgetting one of the four places that decide it would ship silently.
    """
    chart = next(a for a in artifacts.from_steps([_result_step(form)])
                 if a["kind"] == "chart")
    assert chart["form"] == "grouped-bar"
    assert chart["formRequested"] == form, (
        "the downgrade is invisible, which is how a missing renderer ships")


@pytest.mark.parametrize("form", ["", "grouped-bar", "line", "area", "histogram"])
def test_nothing_is_reported_as_a_downgrade_when_nothing_was_lost(form):
    """The false-positive half, and it is the one that gets a check deleted.

    An ordinary measurement block carries NO form at all, and a histogram
    genuinely is bars over bins. A `formRequested` on either would put a
    correction beside every correct chart in the product.
    """
    chart = next(a for a in artifacts.from_steps([_result_step(form)])
                 if a["kind"] == "chart")
    assert chart["form"] == (form if form in {"line", "area"} else "grouped-bar")
    assert "formRequested" not in chart


def test_a_renderer_must_state_what_it_can_draw():
    """`supported` has no default on purpose.

    A renderer that cannot say what it draws is the condition the silent
    downgrade came from, so the signature refuses to let a caller skip it.
    """
    with pytest.raises(TypeError):
        visualization.render_form("network")  # type: ignore[call-arg]


def test_every_known_form_is_drawable_by_someone():
    """The registry is not allowed to name a form no producer emits.

    A vocabulary that drifts ahead of the renderers is how the four
    uncoordinated copies happened in the first place.
    """
    drawn_somewhere = {
        "grouped-bar", "line", "area", "scatter", "bubble", "heatmap",
        "geo-map", "pie", "donut",
    }
    for form in visualization.KNOWN_FORMS:
        resolved = visualization.ALIASES.get(form, form)
        assert resolved in drawn_somewhere, (
            f"{form} is in KNOWN_FORMS and nothing draws it")


# ---------------------------------------------------------------- the budget


def test_the_visualization_engine_costs_no_preamble(alpha_reachable):
    """+0, asserted as EQUALITY. Headroom under the ceiling is 36 tokens.

    A new tool would have cost +94 on every turn of every run even unoffered,
    and a new `ACTION_SCHEMA` property +644 to +1,225. This module is read by
    the chat route and the artifact reader, neither of which the model sees.
    """
    from app.engines import agent_loop
    from app.engines.agent_loop import ACTION_SCHEMA

    measured = agent_loop.preamble_tokens(alpha_reachable)
    assert measured == 9254, f"the alpha preamble moved to {measured}"
    assert measured <= ALPHA_RUN_CEILING
    assert len(ACTION_SCHEMA["properties"]["tool"]["enum"]) == 31
    assert "visualization" not in str(ACTION_SCHEMA)
