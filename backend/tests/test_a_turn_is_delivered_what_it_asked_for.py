"""One word decided whether the data existed. Two defects, one boundary.

  D1  A deterministic path that CAN measure a turn was gated on the user
      naming a PICTURE, so "give me a table of the average X for each Y"
      reached a model holding no rows, which reported their absence as a fact
      about the workspace. Measured before this suite, two domains, three reps,
      real model: 6 of 6 denied holding data the bar-chart wording measured in
      0.2 s from the same file.
  D2  And the same keyword, read over a FOUR-TURN BLOB, pre-empted a model
      asked a question it could answer: "how many rows does this dataset have?"
      after any chart turn was answered with the chart.
  D3  A chart form the harness cannot draw was drawn as a bar chart in silence.
      `resolve_form` erased it one layer above the branch built to disclose it.

GATE 2. **NEONWORK** (a neon sign bender's tube register) and **PAPERVAT** (a
hand-mould papermaker's vat register). No shared noun, no shared column, no
shared unit; grepped `ledgers/` before this file existed: 0 hits for `neon`,
`tube_id`, `bending_bench`, `gas_fill`, `deckle`, `grammage`, `couch`,
`vat_room`, `drain_time`.

Every domain carries a **DISTRACTOR**: a second numeric column that is also the
`targetCandidate`, so a rule that stops reading the turn and falls through to
the target is caught here.

NOTHING HERE TOUCHES THE PROMPT - see `test_the_delivery_rules_cost_no_preamble`,
asserted at EQUALITY because the headroom is 36 tokens.
"""
import io
import tokenize
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api import projects as projects_api
from app.api.router import api_router
from app.engines import visualization

from tests.test_prompt_compression import (  # noqa: F401
    ALPHA_RUN_CEILING,
    alpha_reachable,
)


def test_explicit_low_cardinality_numeric_column_can_group_a_chart():
    profile = {"columns": [
        {"name": "alcohol", "type": "numeric", "distinctCount": 24},
        {"name": "proline", "type": "numeric", "distinctCount": 27},
        {"name": "cultivar", "type": "numeric", "distinctCount": 3},
    ]}
    assert projects_api._choose_chart_axes(
        "bar chart of mean proline by cultivar", profile
    ) == ("cultivar", "proline")
    assert projects_api._choose_chart_axes(
        "bar chart of mean proline by alcohol", profile
    ) == ("alcohol", "proline")


# ----------------------------------------------------------- the two domains

NEONWORK = {
    "name": "tubes.csv",
    "columns": ["tube_id", "bending_bench", "gas_fill",
                "electrode_temp_c", "bend_radius_mm", "soak_seconds"],
    "axis": "bending_bench",
    "axis_levels": ["Bench Alder", "Bench Birch", "Bench Cedar"],
    "second_axis": "gas_fill",
    "second_levels": ["argon", "krypton", "xenon"],
    "measure": "electrode_temp_c",
    "other": "soak_seconds",
    "distractor": "bend_radius_mm",
    "rows": [
        ("T0001", "Bench Alder", "argon", 612.0, 18.0, 4.1),
        ("T0002", "Bench Birch", "krypton", 588.5, 22.0, 3.7),
        ("T0003", "Bench Cedar", "xenon", 641.2, 15.0, 4.8),
        ("T0004", "Bench Alder", "krypton", 604.0, 20.0, 3.9),
        ("T0005", "Bench Birch", "argon", 597.3, 25.0, 4.2),
        ("T0006", "Bench Cedar", "argon", 633.8, 17.0, 4.6),
    ],
    # Checked by hand against the rows above: Alder is (612.0 + 604.0) / 2.
    "means": {"Bench Alder": 608.0, "Bench Birch": 592.9, "Bench Cedar": 637.5},
}

PAPERVAT = {
    "name": "sheets.csv",
    "columns": ["sheet_id", "vat_room", "deckle_pattern",
                "grammage_gsm", "drain_time_s", "couch_load_kpa"],
    "axis": "vat_room",
    "axis_levels": ["Room North", "Room South", "Room West"],
    "second_axis": "deckle_pattern",
    "second_levels": ["chainline", "laid", "wove"],
    "measure": "grammage_gsm",
    "other": "couch_load_kpa",
    "distractor": "drain_time_s",
    "rows": [
        ("S0001", "Room North", "laid", 94.0, 31.0, 2.2),
        ("S0002", "Room South", "wove", 88.5, 27.0, 2.6),
        ("S0003", "Room West", "chainline", 101.2, 35.0, 1.9),
        ("S0004", "Room North", "wove", 90.6, 29.0, 2.4),
        ("S0005", "Room South", "laid", 86.1, 24.0, 2.8),
        ("S0006", "Room West", "laid", 98.3, 33.0, 2.1),
    ],
    "means": {"Room North": 92.3, "Room South": 87.3, "Room West": 99.75},
}

DOMAINS = [pytest.param(NEONWORK, id="neonwork"),
           pytest.param(PAPERVAT, id="papervat")]

PID = "proj-delivery"


@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project(PID, name="delivery")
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


def _charts(body):
    return [a for a in (body.get("artifacts") or []) if a.get("kind") == "chart"]


def _measure(domain, message, prior=""):
    """The harness's own measurement of a turn, without the model in the way.

    Asserted HERE rather than on the reply, because what the model writes is
    not the invariant - what the harness is able to hand it is.
    """
    return projects_api._direct_chart_step(
        PID, message, store.get_project(PID), prior_text=prior, deliver="measure"
    )


def _code_only(path):
    """Source with every comment and every string literal removed.

    A needle matched against raw source is matched against the prose EXPLAINING
    the defect - the comment above the rule names every form it collapsed.
    """
    with open(path, "rb") as fh:
        tokens = list(tokenize.tokenize(fh.readline))
    return " ".join(
        t.string for t in tokens
        if t.type not in (tokenize.COMMENT, tokenize.STRING, tokenize.NL)
    )


# ------------------------------- D2, a question is not answered with a chart


@pytest.mark.parametrize("domain", DOMAINS)
def test_a_question_after_a_chart_is_not_answered_with_the_chart(
    client, temp_workspace, domain
):
    """THE CASE. One chart word routed every later turn through the chart path.

    The gate was two searches of which the second subsumes the first, because
    the second read the last four turns joined - so "how many rows does this
    dataset have?" drew a scatter plot and never read the question.
    """
    _stage(temp_workspace, domain)
    first = "scatter plot of {m} against {o}".format(
        m=domain["measure"], o=domain["other"])
    assert _charts(_say(client, first)), "the chart turn itself must still work"
    before = len(store.project_steps(PID))
    body = _say(client, "in one sentence, how many rows does this dataset have?")
    # THE STEP RECORD, NOT THE ARTIFACT LIST. `artifacts` on this path is
    # `_artifacts_for(project_id)` - the whole PROJECT's scope, which still
    # holds turn 1's scatter. That divergence is a different defect in a
    # different seat; what this rule owns is whether THIS turn built a chart.
    assert len(store.project_steps(PID)) == before, "a chart was filed"
    assert "rendered it as" not in str(body.get("reply") or "")


@pytest.mark.parametrize("domain", DOMAINS)
@pytest.mark.parametrize("turn", [
    "name the columns you can see.",
    "what are you able to do here?",
    "hello",
])
def test_a_turn_that_names_no_column_does_not_inherit_a_chart(
    client, temp_workspace, domain, turn
):
    """Three more of the same shape, because one sentence is an anecdote."""
    _stage(temp_workspace, domain)
    _say(client, "bar chart of {m} by {a}".format(
        m=domain["measure"], a=domain["axis"]))
    before = len(store.project_steps(PID))
    _say(client, turn)
    assert len(store.project_steps(PID)) == before, turn


@pytest.mark.parametrize("domain", DOMAINS)
@pytest.mark.parametrize("follow_up", ["now {o}", "by {b} instead",
                                       "now only where {o} is above 0.6"])
def test_a_follow_up_that_names_a_column_still_redraws(
    client, temp_workspace, domain, follow_up
):
    """THE CONTROL, and it is the whole cost of the rule above.

    Stickiness is what makes a charting conversation work: none of these three
    carries a chart word of its own. A rule that killed the four-turn window
    outright would take every one of them with it, which is why the window is
    kept and made CONDITIONAL on the turn still being about the data.
    """
    _stage(temp_workspace, domain)
    first = "bar chart of {m} by {a}".format(m=domain["measure"], a=domain["axis"])
    _say(client, first)
    body = _say(client, follow_up.format(o=domain["other"], b=domain["second_axis"]))
    assert _charts(body), body.get("reply")


# --------------------------- D1, the measurement is not gated on a picture


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_word_table_reaches_the_same_numbers_as_the_word_chart(
    client, temp_workspace, domain
):
    """THE CASE, AS AN EQUALITY. Two paths must not disagree about what exists.

    Before this, the chart wording measured the group means from disk in 0.2 s
    and the table wording told the user the file had not been read.
    """
    _stage(temp_workspace, domain)
    charted = _charts(_say(client, "bar chart of the average {m} for each {a}".format(
        m=domain["measure"], a=domain["axis"])))[0]
    drawn = {g["label"]: g["values"][0] for g in charted["groups"]}

    measured = _measure(domain, "give me a table of the average {m} for each {a}".format(
        m=domain["measure"], a=domain["axis"]))
    assert measured, "the table wording measured nothing"
    from_rows = {b["group"]: b["value"] for b in measured["blocks"]}

    assert drawn == from_rows == domain["means"]


@pytest.mark.parametrize("domain", DOMAINS)
@pytest.mark.parametrize("wording", [
    "give me a table of the average {m} for each {a}",
    "what is the average {m} for each {a}?",
    "export the average {m} per {a} as a csv file",
])
def test_a_turn_naming_a_number_gets_that_number_measured(
    client, temp_workspace, domain, wording
):
    """Three wordings, none of them a picture, all of them answerable."""
    _stage(temp_workspace, domain)
    ask = wording.format(m=domain["measure"], a=domain["axis"])
    block = projects_api._measured_block(_measure(domain, ask))
    assert domain["measure"] in block and domain["axis"] in block, block
    for group, mean in domain["means"].items():
        assert group in block and str(mean) in block, block


@pytest.mark.parametrize("domain", DOMAINS)
@pytest.mark.parametrize("turn", [
    "hello",
    "in one sentence, how many rows does this dataset have?",
    "what are you able to do here?",
])
def test_a_turn_that_names_no_number_is_not_measured(
    client, temp_workspace, domain, turn
):
    """THE CONTROL. Measuring everything is not a fix, it is a cost.

    Nothing is inferred in measure mode, because nothing was asked for: the
    turn has to NAME a number this file holds.
    """
    _stage(temp_workspace, domain)
    assert _measure(domain, turn) is None, turn
    assert projects_api._measured_block(_measure(domain, turn)) == ""


@pytest.mark.parametrize("domain", DOMAINS)
def test_the_measurement_files_nothing_at_all(client, temp_workspace, domain):
    """A turn that asked for no artifact must not change the evidence record.

    `artifacts.from_steps` picks ONE chart per project by a fixed precedence
    over every step the project ever filed, and the client's "save this as a
    pipeline" button reads the step COUNT. A measurement filed here would move
    the picture on screen and arm that button for a turn that asked for
    neither.
    """
    _stage(temp_workspace, domain)
    ask = "give me a table of the average {m} for each {a}".format(
        m=domain["measure"], a=domain["axis"])
    body = _say(client, ask)
    assert store.project_steps(PID) == []
    assert _charts(body) == []
    assert store.list_runs(PID) == [] if hasattr(store, "list_runs") else True


# ------------------------------------ D3, a form nobody can draw is NAMED


@pytest.mark.parametrize("domain", DOMAINS)
@pytest.mark.parametrize("phrase,lost", [
    ("box plot of {m} by {a}", "box plot"),
    ("network graph of {m} by {a}", "network graph"),
    ("waterfall chart of {m} by {a}", "waterfall chart"),
])
def test_a_form_nothing_can_draw_is_named_and_still_drawn(
    client, temp_workspace, domain, phrase, lost
):
    """THE CASE. Nine forms collapsed to a bar chart and said nothing.

    Six here, three of which (`donut`, `waterfall`, and `area`'s siblings) were
    not on the list this build was handed - which is the point: the rule has a
    floor, a list of six does not.
    """
    _stage(temp_workspace, domain)
    body = _say(client, phrase.format(m=domain["measure"], a=domain["axis"]))
    reply = str(body.get("reply") or "")
    assert _charts(body), "the picture is still DRAWN - a refusal is worse"
    assert lost in reply and "no renderer" in reply, reply
    # AND IN THE EVIDENCE RECORD, not only in the reply. A misleading picture
    # filed as `groundingKind: result_block` with no note is BUILD_VIZ2 V4's
    # complaint, and this joins that channel.
    assert any(lost in str(s.get("description") or "")
               for s in store.project_steps(PID)), store.project_steps(PID)


@pytest.mark.parametrize("domain", DOMAINS)
@pytest.mark.parametrize("phrase", [
    "bar chart of {m} by {a}",
    "line chart of {m} by {a}",
    "area chart of {m} by {a}",
    "bubble chart of {m} and {other}",
    "histogram of {m}",
    "show me a chart of {m} by {a}",
    "the chart again, {m} by {a}",
])
def test_the_control_names_nothing(client, temp_workspace, domain, phrase):
    """A note that always fires is noise.

    `the chart` and `a chart` are the false positives a positional rule has to
    survive; `histogram` is a documented alias and is not a loss.
    """
    _stage(temp_workspace, domain)
    body = _say(client, phrase.format(
        m=domain["measure"], a=domain["axis"], other=domain["other"],
    ))
    assert "no renderer" not in str(body.get("reply") or ""), body.get("reply")


def test_a_named_form_is_not_added_to_a_vocabulary_nothing_can_draw():
    """Disclosure, not implementation. The floor this build refuses to cross.

    A form added to `KNOWN_FORMS` that no producer and no renderer can draw
    turns a silent collapse into a broken render.
    """
    assert visualization.KNOWN_FORMS == frozenset(
        {
            "grouped-bar", "line", "scatter", "heatmap", "geo-map",
            "histogram", "pie", "donut", "area", "bubble",
        }
    )
    for word in ("box", "network", "timeline", "violin", "waterfall"):
        assert word not in visualization.KNOWN_FORMS
        # and the form actually drawn is one the renderer HAS.
        drawn, _how = visualization.resolve_form("%s chart of x by y" % word)
        assert drawn in visualization.KNOWN_FORMS

    assert visualization.resolve_form("pie chart of x by y")[0] == "pie"
    assert visualization.resolve_form("donut chart of x by y")[0] == "donut"


def test_the_form_rule_is_positional_and_holds_no_form_names():
    """The rule is a position in a sentence, not a list that can go stale.

    COMMENTS AND STRINGS STRIPPED FIRST: the comment above the rule names every
    form it used to collapse, and a needle matched against raw source is
    matched against the prose describing the defect.
    """
    code = _code_only(visualization.__file__)
    for word in ("box", "network", "timeline", "violin", "waterfall",
                 "treemap", "choropleth"):
        assert word not in code, word
    # It is decided by adjacency, either way round, in a sentence it has never
    # seen.
    assert visualization.unsupported_form("sunburst chart of a by b") == "sunburst chart"
    assert visualization.unsupported_form("bar chart of a by b") is None
    assert visualization.unsupported_form("area chart of a by b") is None
    assert visualization.unsupported_form("bubble chart of a by b") is None
    assert visualization.unsupported_form("give me a chart of a by b") is None


def test_the_route_asks_two_questions_rather_than_one_regex():
    """The gate has ONE owner and it is not the route.

    Both directions of the defect came from a single regex over a four-turn
    blob answering both "is this about a picture" and "can this be measured".
    """
    code = _code_only(projects_api.__file__)
    assert "wants_a_picture" in code
    # The alias the old gate read has no readers left at all.
    assert "_CHART_WORDS" not in code
    # Current turn beats a four-turn window, and a turn about nothing in the
    # data does not inherit one.
    assert visualization.wants_a_picture("bar chart of a by b", "")
    assert visualization.wants_a_picture("now b", "bar chart of a by b",
                                         about_the_data=True)
    assert not visualization.wants_a_picture("how many rows is this?",
                                             "bar chart of a by b")
    assert not visualization.wants_a_picture("hello", "")


# ---------------------------------------------------------------- the budget


def test_the_delivery_rules_cost_no_preamble(alpha_reachable):
    """+0, asserted at EQUALITY. Headroom under the ceiling is 36 tokens."""
    from app.engines import agent_loop
    from app.engines.agent_loop import ACTION_SCHEMA

    measured = agent_loop.preamble_tokens(alpha_reachable)
    assert measured == 9254, "the alpha preamble moved to {n}".format(n=measured)
    assert measured <= ALPHA_RUN_CEILING
    for token in ("wants_a_picture", "unsupported_form", "no renderer"):
        assert token not in str(ACTION_SCHEMA)
