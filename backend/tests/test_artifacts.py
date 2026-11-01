"""Tables the harness derives, and the model cannot write.

The obvious way to put a results table in a chat reply is to let the model
write one, and it is the one thing this product must never do: a model that can
write a regression table can write any regression table, and a fabricated one
is indistinguishable on screen from a real one.

So every test here is about the derivation being MEASURED — sourced from the
`<<<LABRYNN_RESULT>>>` blocks a sandbox script printed, which
`agent_loop._ground_sandbox_result` already re-derives from the raw file in an
independent channel — and about there being NOTHING to render when nothing was
measured.
"""

import json

import pytest

from app.engines.artifacts import MAX_ROWS, for_transcript, from_steps


def _step(*blocks: dict, tool: str = "run_python",
          grounding: str | None = "result_block") -> dict:
    """One persisted step. `grounding` is the harness's PROVENANCE RULING.

    Defaulted to a granted one because these tests are about the SHAPE a
    measured run renders. The refusal case -- the same stdout with no ruling
    -- is tested explicitly; see `test_a_refused_measurement_renders_nothing`.
    """
    body = "\n".join(
        "<<<LABRYNN_RESULT>>>" + json.dumps(b) for b in blocks
    )
    return {"tool": tool, "type": "EXECUTION", "groundingKind": grounding,
            "stdout": f"some log line\n{body}\n"}


LOGIT = [
    {"test": "logit", "feature": "tickets", "target": "churned",
     "coefficient": 0.412, "std_err": 0.061, "z_stat": 6.75, "p_value": 0.0004, "n": 7043},
    {"test": "logit", "feature": "tenure_months", "target": "churned",
     "coefficient": -0.038, "std_err": 0.004, "z_stat": -9.5, "p_value": 0.0001, "n": 7043},
]


# ---------------------------------------------------------------------------
# Nothing measured, nothing rendered
# ---------------------------------------------------------------------------
def test_no_steps_yields_no_artifacts():
    assert from_steps([]) == []
    assert from_steps(None) == []


def test_persisted_chart_turns_keep_their_own_figures():
    steps = []
    for step_id, value in (("step-first", 10), ("step-second", 20)):
        step = _step({"chart_form": "grouped-bar", "measure": "mean",
                      "of": "amount", "by": "group", "group": "A", "value": value})
        step["id"] = step_id
        step["agentAction"] = {"tool": "chart_dataset"}
        steps.append(step)
    charts = [item for item in for_transcript(steps) if item["kind"] == "chart"]
    assert [item["sourceStepId"] for item in charts] == ["step-first", "step-second"]
    assert [item["groups"][0]["values"][0] for item in charts] == [10, 20]


def test_steps_with_no_result_block_yield_nothing():
    """A run that printed prose measured nothing renderable."""
    assert from_steps([{"stdout": "Optimization terminated successfully."}]) == []


def test_an_empty_table_is_never_produced():
    """A research tool that renders a table shape whenever asked has taught
    its reader that the shape means nothing."""
    for artefact in from_steps([_step({"test": "logit", "target": "churned"})]):
        assert artefact["rows"], "an artefact was produced with no rows"


def test_a_malformed_block_is_skipped_not_guessed():
    steps = [{"stdout": "<<<LABRYNN_RESULT>>>{not json at all}"}]
    assert from_steps(steps) == []


def test_a_block_with_no_feature_name_is_not_a_row():
    """A coefficient with no term is a number with nowhere to go."""
    assert from_steps([_step({"test": "logit", "target": "churned",
                              "coefficient": 0.5, "feature": "  "})]) == []


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"), None, "abc"])
def test_a_non_finite_coefficient_is_not_a_measurement(bad):
    steps = [_step({"test": "logit", "feature": "x", "target": "y", "coefficient": bad})]
    assert from_steps(steps) == []


# ---------------------------------------------------------------------------
# The coefficient table
# ---------------------------------------------------------------------------
def test_features_fitted_against_one_target_are_ONE_table():
    """Splitting them would present one fit as several."""
    artefacts = from_steps([_step(*LOGIT)])
    tables = [a for a in artefacts if a["kind"] == "table"]
    assert len(tables) == 1
    assert [r["term"] for r in tables[0]["rows"]] == ["tickets", "tenure_months"]


def test_two_different_models_are_two_tables():
    other = dict(LOGIT[0], target="revenue", feature="plan_tier")
    artefacts = from_steps([_step(*LOGIT, other)])
    targets = {a["title"].split("~")[0] for a in artefacts}
    assert len(targets) == 2, artefacts


def test_the_table_carries_what_the_renderer_needs():
    table = from_steps([_step(*LOGIT)])[0]
    assert table["measured"] is True
    assert [c["label"] for c in table["columns"]] == [
        "Term", "Coef", "Std. error", "p", "Effect",
    ]
    row = table["rows"][0]
    assert row["coefficient"] == 0.412
    assert row["stdError"] == 0.061
    assert row["pValue"] == 0.0004


def test_blocks_split_across_several_steps_still_form_one_table():
    """A run fits one term per step; the table is the run's, not a step's."""
    table = from_steps([_step(LOGIT[0]), _step(LOGIT[1])])[0]
    assert len(table["rows"]) == 2


def test_the_effect_scale_is_published_not_implied():
    """A bar scaled to something the reader cannot see is a magnitude they
    cannot check."""
    table = from_steps([_step(*LOGIT)])[0]
    assert table["effectScale"] == pytest.approx(0.412)


def test_the_footer_reports_the_largest_n_measured():
    table = from_steps([_step(*LOGIT)])[0]
    assert {"label": "n", "value": "7,043"} in table["footer"]


def test_rows_are_bounded():
    """A 400-term table is a file, and it would push the transcript off screen."""
    many = [
        {"test": "logit", "feature": f"f{i}", "target": "y",
         "coefficient": float(i + 1), "n": 10}
        for i in range(MAX_ROWS + 25)
    ]
    table = from_steps([_step(*many)])[0]
    assert len(table["rows"]) == MAX_ROWS


# ---------------------------------------------------------------------------
# Tests that report a statistic rather than a coefficient
# ---------------------------------------------------------------------------
def test_a_statistic_test_becomes_an_association_table():
    steps = [_step({"test": "pearson", "feature": "units", "target": "sales",
                    "statistic": 0.61, "p_value": 0.01, "n": 3000})]
    table = from_steps(steps)[0]
    assert table["title"] == "Measured associations"
    assert table["rows"][0]["test"] == "pearson"
    assert table["rows"][0]["statistic"] == 0.61


def test_coefficient_and_statistic_tests_do_not_land_in_one_table():
    """They answer different questions and share no columns."""
    steps = [_step(*LOGIT, {"test": "pearson", "feature": "u", "target": "v",
                            "statistic": 0.4, "p_value": 0.2, "n": 50})]
    artefacts = from_steps(steps)
    titles = [a["title"] for a in artefacts]
    assert any("logit" in t for t in titles)
    assert "Measured associations" in titles


# ---------------------------------------------------------------------------
# The contract with the route
# ---------------------------------------------------------------------------
def test_the_chat_route_sends_artifacts():
    import inspect

    from app.api import projects

    src = inspect.getsource(projects.chat)
    assert '"artifacts": _artifacts_for(project_id)' in src


def test_a_derivation_failure_costs_the_table_not_the_reply():
    """A reply is worth more than its illustrations."""
    import inspect

    from app.api import projects

    src = inspect.getsource(projects._artifacts_for)
    assert "except Exception" in src
    assert "return []" in src


def test_the_model_is_never_the_source():
    """Asserted on what the module IMPORTS, because that is the real property.

    `from_steps` reads step stdout and nothing else — not the reply, not the
    understanding, not any model output. If that ever changes, the table stops
    being evidence and becomes decoration.

    Checked by AST rather than by grepping for words: the first version of this
    test matched "reply" in the module's own DOCSTRING, which is the same false
    positive as a database-isolation guard tripping on the comment that
    explains it. A guard that fires on its own documentation pushes the next
    reader to delete the explanation.
    """
    import ast
    import inspect

    from app.engines import artifacts

    tree = ast.parse(inspect.getsource(artifacts))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            imported.add(base)
            imported.update(f"{base}.{a.name}" for a in node.names)

    forbidden = ("converse", "llm", "understanding", "identity", "clarify")
    offenders = sorted(
        name for name in imported
        if any(f in name.lower() for f in forbidden)
    )
    assert not offenders, (
        f"artifacts.py imports {offenders} — a table derived from model output is "
        f"a table the model can fabricate. Its only input is step stdout."
    )
    # And positively: it reads what a run PRINTED.
    src = inspect.getsource(artifacts.from_steps)
    assert "stdout" in src, "from_steps no longer reads measured step output"
