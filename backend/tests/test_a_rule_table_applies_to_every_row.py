"""`match_rules` answers "which rules apply to ONE case". Nothing answered the
other shape: a table of cases, and the rule that governs each.

That is a rate card against an order book, a tax table against transactions, an
eligibility matrix against applicants, a shipping card against shipments. With
no grounded path, a run writes the join by hand in a script -- and gets the
constraint semantics inconsistently wrong. MEASURED, DABstep 2768, inside one
hand-written function:

    if rule.get('card_scheme') != cs:          continue   # strict
    if rule_ic is not None and rule_ic != ic:  continue   # unset ok
    if rule_aci and aci not in rule_aci:       continue   # unset ok

Two of three columns read an unset cell as "applies to all"; the third did not.
"""
import json

import pandas as pd
import pytest

from app.engines.data_engine import TransformError, transform_dataset

# A rate card. BASE is scoped by nothing, so it applies to every order that no
# more specific rule claims.
RATES = [
    {"code": "BASE", "region": [], "tier": [], "rate": 1.0},
    {"code": "EU", "region": ["EU"], "tier": [], "rate": 2.0},
    {"code": "EU_GOLD", "region": ["EU"], "tier": ["GOLD"], "rate": 3.0},
    {"code": "US_GOLD", "region": ["US"], "tier": ["GOLD"], "rate": 4.0},
]

ORDERS = pd.DataFrame({
    "order": [1, 2, 3, 4, 5],
    "region": ["EU", "EU", "US", "AP", "US"],
    "tier": ["GOLD", "BASIC", "GOLD", "BASIC", "SILVER"],
})

MATCH_ON = ["region", "tier"]


@pytest.fixture
def apply(tmp_path):
    def _run(rules=RATES, data=ORDERS, **extra):
        (tmp_path / "rules.json").write_text(json.dumps(rules), encoding="utf-8")
        data.to_csv(tmp_path / "data.csv", index=False)
        op = {"op": "apply_rules", "right": "rules.json",
              "on": MATCH_ON, "rule_id": "code"}
        op.update(extra)
        out = transform_dataset(str(tmp_path / "data.csv"), [op],
                                output_path="out.csv")
        return pd.read_csv(tmp_path / "out.csv"), out["operations"][0]["detail"]
    return _run


# ---------------------------------------------------------------------------
# The semantics
# ---------------------------------------------------------------------------
def test_an_unset_column_applies_to_every_value(apply):
    """The whole operation. AP names no rule, and SILVER names none, but BASE is
    scoped by nothing so it governs both."""
    got, _ = apply()
    by_order = dict(zip(got["order"], got["code"]))
    assert by_order[4] == "BASE", "an unscoped rule did not reach a value no rule names"
    assert by_order[5] == "BASE"


def test_the_most_specific_rule_wins(apply):
    got, _ = apply()
    by_order = dict(zip(got["order"], got["code"]))
    assert by_order[1] == "EU_GOLD", "a rule scoped on two columns lost to one scoped on one"
    assert by_order[2] == "EU", "tier is unset on EU, so it governs a BASIC order in EU"
    assert by_order[3] == "US_GOLD"


def test_every_row_gets_an_answer(apply):
    got, note = apply()
    assert got["code"].notna().all()
    assert "5 of 5" in note


def test_the_rules_columns_can_be_brought_along(apply):
    got, _ = apply(columns=["rate"])
    assert dict(zip(got["order"], got["rate"]))[1] == 3.0


# ---------------------------------------------------------------------------
# What it refuses to decide
# ---------------------------------------------------------------------------
def test_two_equally_specific_rules_are_reported_not_broken(apply):
    """Picking one would invent an answer the rules table does not contain."""
    rules = [{"code": "A", "region": ["EU"], "tier": [], "rate": 1},
             {"code": "B", "region": [], "tier": ["GOLD"], "rate": 2}]
    got, note = apply(rules=rules,
                      data=pd.DataFrame({"order": [1], "region": ["EU"], "tier": ["GOLD"]}))
    assert bool(got["rule_ambiguous"].iloc[0]) is True
    assert "TWO OR MORE" in note


def test_a_row_no_rule_covers_is_marked_not_guessed(apply):
    rules = [{"code": "X", "region": ["EU"], "tier": ["GOLD"], "rate": 1}]
    got, note = apply(rules=rules,
                      data=pd.DataFrame({"order": [1], "region": ["AP"], "tier": ["BASIC"]}))
    assert pd.isna(got["code"].iloc[0])
    assert "1 matched none" in note


def test_the_note_says_how_many_rules_left_a_column_unset(apply):
    """"5 of 5 matched" reads as a precise selection; it is not one when most
    rules are unscoped, and the reader cannot tell without this."""
    _got, note = apply()
    assert "unset in" in note
    assert "region" in note and "tier" in note


# ---------------------------------------------------------------------------
# Arguments
# ---------------------------------------------------------------------------
def test_a_rules_file_outside_the_dataset_directory_is_refused(tmp_path):
    ORDERS.to_csv(tmp_path / "data.csv", index=False)
    with pytest.raises(TransformError, match="relative|escapes"):
        transform_dataset(str(tmp_path / "data.csv"), [{
            "op": "apply_rules", "right": "../secrets.json",
            "on": MATCH_ON, "rule_id": "code"}], output_path="o.csv")


def test_a_column_that_is_not_there_names_itself(apply):
    with pytest.raises(TransformError, match="nope"):
        apply(on=["nope"])


def test_the_rule_id_is_found_when_not_given(apply):
    """A unique column identifies a rule; requiring the caller to name it is a
    round trip for something the file already says."""
    got, _ = apply(rule_id=None)
    assert "code" in got.columns


def test_a_rules_file_with_no_unique_column_asks_for_one(apply):
    rules = [{"region": ["EU"], "tier": [], "rate": 1},
             {"region": ["EU"], "tier": [], "rate": 1}]
    with pytest.raises(TransformError, match="rule_id"):
        apply(rules=rules, rule_id=None)


# ---------------------------------------------------------------------------
# It is reachable
# ---------------------------------------------------------------------------
def test_the_op_is_registered_everywhere_it_has_to_be():
    """An op the dispatcher runs but the model is never offered is unreachable;
    this session has found five engines in that state."""
    from app.engines.agent_loop import _OP_ARG_SCHEMA
    from app.engines.data_engine import OP_NAMES, _BASE_DIR_OPS, pandas_for

    assert "apply_rules" in OP_NAMES
    assert "apply_rules" in _BASE_DIR_OPS
    for arg in ("right", "on", "rule_id", "columns"):
        assert arg in _OP_ARG_SCHEMA, arg
    _lines, gaps = pandas_for([{"op": "apply_rules"}])
    assert any("apply_rules" in g for g in gaps), (
        "it must declare why it is not plain pandas, like join and match_rules")


def test_it_uses_the_same_predicate_as_match_rules():
    """Two spellings of "does this constraint admit this value" is the defect
    this whole area keeps paying for."""
    import inspect

    from app.engines.data_engine import DataTransformer

    src = inspect.getsource(DataTransformer.apply_rules)
    assert "_rule_cell_matches" in src
    assert "_rule_cell_is_open" in src


def test_an_absolute_rules_path_is_refused(tmp_path):
    """Two checks overlap here -- the explicit `is_absolute()/..` test and
    `relative_to`. Either alone catches these; both are kept because `join`
    carries the same pair and a reader comparing them should find them alike."""
    ORDERS.to_csv(tmp_path / "data.csv", index=False)
    with pytest.raises(TransformError, match="relative|escapes"):
        transform_dataset(str(tmp_path / "data.csv"), [{
            "op": "apply_rules", "right": str(tmp_path / "rules.json"),
            "on": MATCH_ON, "rule_id": "code"}], output_path="o.csv")


# ---------------------------------------------------------------------------
# The path the model actually writes
# ---------------------------------------------------------------------------
def _project(tmp_path):
    """A workspace laid out the way every run's is: data/ under the project."""
    data = tmp_path / "data"
    data.mkdir()
    (data / "rules.json").write_text(json.dumps(RATES), encoding="utf-8")
    ORDERS.to_csv(data / "orders.csv", index=False)
    return data / "orders.csv"


@pytest.mark.parametrize("spelling", ["data/rules.json", "rules.json"])
def test_the_rules_file_resolves_however_the_model_spells_it(tmp_path, spelling):
    """MEASURED, DABstep 2768: the model sent `data/fees.json` -- project-relative,
    which is what `read_file`, `profile_dataset` and `inspect_rows` all take.
    The op resolved against the DATASET's directory, already `data/`, so it
    looked for `data/data/fees.json` and failed three times. `recovery` then read
    three different-argument failures as "the arguments are not the problem" and
    stopped the retry.
    """
    out = transform_dataset(str(_project(tmp_path)), [{
        "op": "apply_rules", "right": spelling,
        "on": MATCH_ON, "rule_id": "code"}], output_path="out.csv")
    assert out["operations"][0]["detail"].startswith("5 of 5")


def test_join_resolves_the_same_way(tmp_path):
    """`join` carried the identical trap and now shares the resolver."""
    src = _project(tmp_path)
    pd.DataFrame({"region": ["EU", "US", "AP"], "vat": [20, 0, 10]}).to_csv(
        src.parent / "vat.csv", index=False)
    transform_dataset(str(src), [{
        "op": "join", "right": "data/vat.csv", "on": ["region"]}],
        output_path="j.csv")
    assert "vat" in pd.read_csv(src.parent / "j.csv").columns


def test_a_missing_file_says_where_it_looked(tmp_path):
    with pytest.raises(TransformError, match="Tried"):
        transform_dataset(str(_project(tmp_path)), [{
            "op": "apply_rules", "right": "nope.json",
            "on": MATCH_ON, "rule_id": "code"}], output_path="o.csv")


@pytest.mark.parametrize("shape", ["dotdot", "absolute"])
def test_a_readable_file_outside_the_project_is_still_refused(tmp_path, shape):
    """THE FILE HAS TO EXIST, or the test passes for the wrong reason.

    Written first as `"../escape.json"` against nothing, matching
    `relative|does not exist` -- so deleting the containment guard entirely
    still passed, because the path was missing either way. Mutation testing
    found it. A real file is placed where the escape would land.
    """
    src = _project(tmp_path)
    outside = tmp_path.parent / "escape.json"
    outside.write_text(json.dumps(RATES), encoding="utf-8")
    name = f"../../{outside.name}" if shape == "dotdot" else str(outside)
    with pytest.raises(TransformError, match="relative|does not exist"):
        transform_dataset(str(src), [{
            "op": "apply_rules", "right": name,
            "on": MATCH_ON, "rule_id": "code"}], output_path="o.csv")
