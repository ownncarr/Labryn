"""A selection out of a rules table, matched strictly, is the wrong answer.

MEASURED, DABstep 1480: "Which fee IDs apply to account_type = H and aci = D?"
The run loaded fees.json in run_python, required both columns to name the value,
and answered eight ids. Gold is twenty-eight. Recomputing both readings confirms
its eight ARE the strict-match set exactly, and every id it dropped belongs to a
rule leaving one of those columns UNSET -- which applies to every value.

`_nothing_matched_a_rules_table` is this defect with a NEGATIVE conclusion and
its docstring says the guard belongs on the conclusion, not the operation. It
recognised one conclusion shape. `sensitivity` cannot reach it either: it
re-runs an OP LIST, and a run that filters inside a script has no ops.
"""
import json

import pandas as pd
import pytest

from app.engines.agent_loop import AgentLoop, Step
from app.engines.run_state import RunState

# `is_rules_table` needs >= _UNSET_NOTE_MIN_ROWS (5) unset cells and >= 40% of
# rows unset, in >= 2 columns. A toy 5-row frame is not a rules table and the
# detector is right to say so - the fixture has to be one.
RULES = (
    [{"ID": i, "account_type": [], "aci": [], "rate": i} for i in range(1, 11)]
    + [{"ID": 10 + i, "account_type": ["H"], "aci": ["D"], "rate": i} for i in range(1, 6)]
    + [{"ID": 20 + i, "account_type": ["R"], "aci": ["A"], "rate": i} for i in range(1, 6)]
)


@pytest.fixture
def loop(tmp_path, monkeypatch):
    """A real file on disk, resolved through a patched workspace root, so the
    scan under test actually runs."""
    import app.engines.agent_loop as al

    def _make(rows=RULES, name="fees.json"):
        path = tmp_path / name
        if name.endswith(".json"):
            path.write_text(json.dumps(rows), encoding="utf-8")
        else:
            pd.DataFrame(rows).to_csv(path, index=False)
        monkeypatch.setattr(al.wt, "resolve_in_project",
                            lambda pid, p: tmp_path / str(p).rsplit("/", 1)[-1])
        lp = AgentLoop.__new__(AgentLoop)
        lp.state = RunState()
        lp.project_id = "t"
        return lp

    return _make


def _step(tool="run_python", ok=True, **args):
    return Step(index=0, thought="", tool=tool, args=args, observation="",
                ok=ok, duration_sec=0.0)


READ = [_step("read_file", path="data/fees.json")]
READ_POLICIES = [_step("read_file", path="data/policies.json")]


# ---------------------------------------------------------------------------
# The measured case
# ---------------------------------------------------------------------------
def test_a_list_of_ids_from_a_rules_table_is_refused(loop):
    said = loop()._selected_from_a_rules_table(READ, "The fee IDs are 3, 12, 40.")
    assert said
    assert "RULES TABLE" in said
    assert "match_rules" in said
    assert "NOT SCOPED" in said


def test_the_refusal_names_the_file_and_the_unset_columns(loop):
    said = loop()._selected_from_a_rules_table(READ, "Applicable: 3, 12.")
    assert "fees.json" in said
    assert "account_type" in said or "aci" in said


def test_it_says_the_strict_reading_may_be_kept(loop):
    """A run that meant strict matching must be able to finish, or the guard
    replaces the run's choice with the harness's."""
    said = loop()._selected_from_a_rules_table(READ, "IDs 3, 12.")
    assert "not be stopped twice" in said


# ---------------------------------------------------------------------------
# Silence -- the larger half
# ---------------------------------------------------------------------------
def test_using_match_rules_says_nothing(loop):
    """That op already reads an unset cell as unscoped, so the choice was made."""
    steps = READ + [_step("transform_data",
                          ops=[{"op": "match_rules", "selectors": {"aci": "D"}}])]
    assert loop()._selected_from_a_rules_table(steps, "IDs 3, 12, 40.") == ""


def test_a_single_value_is_a_lookup_not_a_selection(loop):
    assert loop()._selected_from_a_rules_table(READ, "The fee ID is 3.") == ""


@pytest.mark.parametrize("answer", [
    pytest.param("", id="empty"),
    pytest.param("The average fee is 0.120132.", id="a-figure-not-a-selection"),
    pytest.param("No rule applies.", id="a-negative-answer-is-the-other-guard"),
])
def test_an_answer_that_is_not_a_selection_says_nothing(loop, answer):
    assert loop()._selected_from_a_rules_table(READ, answer) == "", answer


def test_a_run_that_touched_no_rules_table_says_nothing(loop):
    lp = loop()
    assert lp._selected_from_a_rules_table([], "IDs 3, 12, 40.") == ""


def test_an_ordinary_table_is_not_a_rules_table(loop, tmp_path):
    """NON-VACUITY on the detector: a dense frame has no unset constraints and
    must cost nothing."""
    from app.engines.data_engine import is_rules_table

    dense = pd.DataFrame({"id": [1, 2, 3], "a": ["x", "y", "z"], "b": [1, 2, 3]})
    assert not is_rules_table(dense)


# ---------------------------------------------------------------------------
# One scan, and it is in the batched group
# ---------------------------------------------------------------------------
def test_both_guards_read_the_same_scan():
    """The negative-conclusion guard and this one asked the same question of the
    same files by two copies of the same loop; a second copy drifts."""
    import inspect

    src = inspect.getsource(AgentLoop._nothing_matched_a_rules_table)
    assert "_rules_tables_touched" in src
    assert "is_rules_table" not in src, "the scan is inlined again beside the shared one"


def test_it_is_carried_in_the_batched_refusal_group():
    """A gate of its own spends the run's single bounce on whichever fired
    first -- measured on DABstep 1273."""
    import inspect

    src = inspect.getsource(AgentLoop.run)
    batched = src.split("refusals = abstention + [r for r in (")[1].split(") if r]")[0]
    assert "_selected_from_a_rules_table" in batched


@pytest.mark.parametrize("answer,expect", [
    ("The fee IDs are 3, 12.", True),
    ("Applicable: 3, 12, 40", True),
    ("The fee ID is 3.", False),
    ("The average fee is 1.5, 2.5.", False),
    ("The rate is 0.120132.", False),
])
def test_what_counts_as_a_selection(loop, answer, expect):
    assert bool(loop()._selected_from_a_rules_table(READ, answer)) is expect, answer


NAMED = (
    [{"code": f"OPEN-{i}", "region": [], "tier": [], "premium": i} for i in range(1, 11)]
    + [{"code": f"EU-{i}", "region": ["EU"], "tier": ["GOLD"], "premium": i} for i in range(1, 6)]
    + [{"code": f"US-{i}", "region": ["US"], "tier": ["BASIC"], "premium": i} for i in range(1, 6)]
)


@pytest.mark.parametrize("answer,expect", [
    ("The applicable policies are EU-1, EU-2 and OPEN-3.", True),
    ("Policies EU-1, EU-2.", True),
    ("Only policy EU-1 applies.", False),
    ("The average premium is 7.5.", False),
    ("Coverage is broad across the region.", False),
])
def test_a_selection_of_NON_NUMERIC_keys_is_caught_too(loop, answer, expect):
    """THE GENERALITY CHECK, and it failed the first time.

    The trigger was a regex for comma-separated bare INTEGERS -- which is one
    benchmark's answer format, not a property of the defect. Measured: policy
    codes, clause refs, plan names, rule ids and feature flags were all silent.
    It now reads the answer against the file's OWN key values, so a selection is
    a selection whether its members are `3, 12` or `EU-1, EU-2`.
    """
    lp = loop(rows=NAMED, name="policies.json")
    assert bool(lp._selected_from_a_rules_table(READ_POLICIES, answer)) is expect, answer


def test_a_key_column_is_one_whose_values_are_unique(loop):
    """NON-VACUITY on the key rule: a non-key column's values appearing in the
    answer must not make it a selection. `premium` repeats 1-10 across tiers, so
    naming two premiums names no rows."""
    lp = loop(rows=NAMED, name="policies.json")
    assert lp._selected_from_a_rules_table(READ_POLICIES, "Premiums of 3, 4 were seen.") == ""
