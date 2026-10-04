"""The harness wrote "Answer:" on a question nobody had asked.

`_measured_lead_summary` composes a sentence beginning "Answer:" that names a
leader, a runner-up and the margin between them, read deterministically off a
two-column aggregate in a measured step. That is good work and it was ungated:
it fired at the partial door whenever ANY two-column numeric aggregate sat
among the steps, with no reference to the objective at all.

SO A RUN ASKED SOMETHING ELSE GOT A CONFIDENT WRONG ANSWER. "Is there a trend
over time?", stopped at the partial door with a group-mean table in its
history, was handed "Answer: <group> leads with <n>; the next highest is ..."
-- a harness-authored answer to a question the user did not ask, wearing the
one word a reader trusts most.

ITS SIBLING ALREADY HAD THE RIGHT SHAPE. `_missing_lead_margin` refuses a
finish for a missing margin only when the contract asks for one. Two
recognisers for one notion would have been this project's dominant defect --
one fact, two places -- so the regex is lifted into `_contract_asks_for_a_lead`
and both call it. A question the gate does not think asks for a margin can no
longer be ANSWERED with one.

THE CONTRACT IS THE OBJECTIVE PLUS THE WORKSPACE NOTE, deliberately. On the
milestone's underspecified ask ("figure out what is useful") the objective
says nothing and the user's own note file carries the real question, which the
triage note puts into `_workspace_context`.

TWO DOMAINS SHARING NO VOCABULARY (Gate 2): a trammel net and a withy bolt.
`trammel`, `withy_bolt`, `lekker`, `gansey` each grepped `-riw` against
`ledgers/`, `backend/tests/`, `backend/scripts/` and `backend/app/` -- 0 hits.
"""
from __future__ import annotations

import inspect

import pytest

from app.engines.agent_loop import AgentLoop, RunState, Step

TRAMMEL = {
    "asked": "which trammel berth has the highest mean haul_kg, and by how much "
             "does it lead the next?",
    "not_asked": "is haul_kg trending over the season for each trammel berth?",
    "rows": [("Pennard", 95.75), ("Thrushel", 92.675), ("Wexcombe", 87.875)],
}
GANSEY = {
    "asked": "what is the gap between the richest and poorest withy_bolt yard?",
    "not_asked": "describe how withy_bolt output is distributed across yards.",
    "rows": [("Oxhey", 41.5), ("Cadgwith", 38.25), ("Brackmoor", 30.0)],
}
DOMAINS = [pytest.param(TRAMMEL, id="trammel"), pytest.param(GANSEY, id="gansey")]


def _loop(objective: str, context: str = "") -> AgentLoop:
    lp = AgentLoop.__new__(AgentLoop)
    lp.state = RunState()
    lp.project_id = "proj-lead"
    lp.objective = objective
    lp._workspace_context = context
    return lp


def _aggregate_step(rows) -> Step:
    body = "\n".join(f"  {name},{value}" for name, value in rows)
    return Step(index=4, thought="group and average", tool="transform_data",
                args={"path": "x.csv", "ops": [{"op": "aggregate", "by": ["site"],
                                                "agg": [{"column": "haul_kg",
                                                         "value": "mean"}]}]},
                observation="rowsOut: 3\n" + body, ok=True, duration_sec=0.2)


def _aggregate_observation(header: str, rows) -> str:
    return "rowsOut: 3\n" + header + "\n" + "\n".join(
        f"  {','.join(str(v) for v in row)}" for row in rows)


# ---------------------------------------------------------------------------
# 1. The defect
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_a_question_that_asks_no_margin_gets_no_composed_lead(d):
    lp = _loop(d["not_asked"])
    assert lp._contract_asks_for_a_lead() is False, (
        f"the recogniser thinks {d['not_asked']!r} asks for a margin, so the "
        "composer will answer a question nobody asked")


@pytest.mark.parametrize("d", DOMAINS)
def test_a_question_that_does_ask_still_gets_one(d):
    """NON-VACUITY, and the whole value of the composer. A gate that silenced
    it everywhere would pass the test above for the wrong reason."""
    lp = _loop(d["asked"])
    assert lp._contract_asks_for_a_lead() is True
    said = lp._measured_lead_summary([_aggregate_step(d["rows"])])
    top, second = d["rows"][0], d["rows"][1]
    assert said.startswith("Answer:")
    assert top[0] in said and second[0] in said
    assert f"{top[1] - second[1]:.3f}" in said, (
        f"the margin is not stated in: {said!r}")


# ---------------------------------------------------------------------------
# 2. The contract is the objective PLUS the workspace note
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("d", DOMAINS)
def test_the_users_note_carries_the_contract_when_the_objective_does_not(d):
    """THE MILESTONE'S OWN ASK. "Figure out what is useful" names nothing; the
    real question is in the note file the triage pass read."""
    lp = _loop("I uploaded messy files, figure out what is useful",
               context="Note excerpt from field_notes.txt: " + d["asked"])
    assert lp._contract_asks_for_a_lead() is True, (
        "the question in the user's own note does not reach the recogniser")


def test_an_empty_contract_asks_for_nothing():
    assert _loop("")._contract_asks_for_a_lead() is False


def test_a_loop_with_neither_attribute_does_not_raise():
    """The `getattr` lesson, twice-learned in this file's siblings."""
    lp = AgentLoop.__new__(AgentLoop)
    assert lp._contract_asks_for_a_lead() is False


# ---------------------------------------------------------------------------
# 3. ONE RECOGNISER. Two would be one fact in two places.
# ---------------------------------------------------------------------------
def test_the_gate_and_the_composer_ask_the_same_question():
    """If these diverged, a finish could be refused for omitting a margin the
    composer would never have written -- or answered with one the gate does
    not require."""
    src = inspect.getsource(AgentLoop._missing_lead_margin)
    assert "_contract_asks_for_a_lead" in src, (
        "the gate re-implements the recogniser instead of sharing it")
    assert "asks_margin = re.search" not in src


def test_the_composer_is_not_called_unconditionally():
    # `_partial_answer`, not `_finish_partial` -- the composer sits in the
    # writer, which is what FIELD_08 measured as the source of the 38
    # harness-authored answers.
    src = inspect.getsource(AgentLoop._partial_answer)
    at = src.index("_measured_lead_summary")
    window = src[max(0, at - 300):at + 200]
    assert "_contract_asks_for_a_lead" in window, (
        "the composer still fires on the mere presence of a two-column "
        "aggregate, whatever the run was asked")


@pytest.mark.parametrize("d", DOMAINS)
def test_the_composer_still_refuses_a_table_it_cannot_read(d):
    """Unchanged behaviour, pinned: fewer than two rows is not a ranking."""
    lp = _loop(d["asked"])
    one_row = _aggregate_step(d["rows"][:1])
    assert lp._measured_lead_summary([one_row]) == ""


def test_the_composer_reads_the_result_table_not_any_indented_pair():
    lp = _loop("which site leads, and by how much")
    step = Step(
        index=4, thought="group", tool="transform_data",
        args={"path": "x.csv", "ops": [{"op": "aggregate", "by": ["site"],
                                        "agg": [{"column": "stretch_pct",
                                                 "value": "mean"}]}]},
        observation=(
            "columns[2]: stretch_pct,nulls\n"
            "  stretch_pct,14\n"
            "  cloth_mass_kg,3\n"
            "result[3]{site,stretch_pct}:\n"
            "  Pennard,95.75\n"
            "  Thrushel,92.675\n"
            "  Wexcombe,87.875\n"
        ),
        ok=True, duration_sec=0.2,
    )
    said = lp._measured_lead_summary([step])
    assert "Pennard" in said and "Thrushel" in said
    assert "stretch_pct" in said
    assert "3.075" in said
    assert "cloth_mass_kg" not in said


def test_the_composer_refuses_counts_and_three_column_summaries():
    count_step = Step(
        index=4, thought="count", tool="transform_data",
        args={"path": "x.csv", "ops": [{"op": "aggregate", "by": ["site"],
                                        "agg": [{"column": "rows",
                                                 "value": "count"}]}]},
        observation=_aggregate_observation(
            "result[3]{site,rows}:", [("Pennard", 12), ("Thrushel", 9)]),
        ok=True, duration_sec=0.2,
    )
    three_col = Step(
        index=5, thought="summary", tool="transform_data",
        args={"path": "x.csv", "ops": [{"op": "aggregate", "by": ["site"],
                                        "agg": [{"column": "stretch_pct",
                                                 "value": "mean"}]}]},
        observation=_aggregate_observation(
            "result[3]{site,stretch_pct,n}:",
            [("Pennard", 95.75, 4), ("Thrushel", 92.675, 4)]),
        ok=True, duration_sec=0.2,
    )
    assert AgentLoop._measured_lead_summary([count_step]) == ""
    assert AgentLoop._measured_lead_summary([three_col]) == ""


def test_artifact_gate_reads_deliverable_patterns_not_ordinary_verbs():
    steps: list[Step] = []
    false_positive_asks = [
        "figure out what is going on",
        "map out which variables drive dross",
        "write up what you found",
        "would this save us anything",
        "tell me what the table is saying",
        "is this file even usable",
    ]
    for ask in false_positive_asks:
        assert AgentLoop._missing_requested_deliverable(ask, steps) == ""

    true_asks = [
        "make a spreadsheet I can forward",
        "export the result as a CSV file",
        "build a one-pager report",
        "give me a chart artifact",
        "create outputs/stretch_means.xlsx",
    ]
    for ask in true_asks:
        assert "REQUESTED DELIVERABLE MISSING" in (
            AgentLoop._missing_requested_deliverable(ask, steps))


def test_file_only_answer_catches_any_filename_stem():
    lp = _loop("explain the result and caveat")
    for answer in (
        "See tenterground_summary.csv",
        "Results are in data/dross_by_shop.csv.",
        "Written to outputs/stretch_means.xlsx.",
        "Done: data/t__transformed.csv",
    ):
        assert "FINAL ANSWER IS NOT SELF-CONTAINED" in (
            lp._answer_not_self_contained("explain the result", answer))


def test_nothing_here_knows_a_word_in_advance():
    """Gate 1."""
    src = (inspect.getsource(AgentLoop._contract_asks_for_a_lead)
           + inspect.getsource(AgentLoop._measured_lead_summary)).lower()
    for word in ("trammel", "withy", "lekker", "gansey", "haul"):
        assert word not in src, f"the composer names {word!r}"
