"""A rules table is a table of CONSTRAINTS, and nothing could read one.

Sixteen ops existed and every one treats a cell as a VALUE. None could read a
cell as a constraint -- where a field left empty means the rule is not scoped by
that field at all. That is the shape of every fee schedule, tax table, insurance
eligibility matrix, shipping-rate card and feature flag there is, and it had no
grounded path: the agent had to hand-roll the matching in `run_python`, whose
output is its own word unless it replays.

MEASURED, DABstep 1464 -- "the fee IDs that apply to account_type = R and
aci = B". The rules file holds 1,000 rows, 720 with `account_type: []` and 112
with `aci: []`, and the file's own manual states at line 95 that an unset field
"applies to all possible values of that field". The run returned 50 IDs against
a true 416: exactly the rules naming R and B explicitly. Its logic was
internally consistent and wrong in one place, and the 50 were a strict SUBSET of
the truth -- the hardest kind of wrong answer to notice, because every ID in it
was right.
"""
import pandas as pd
import pytest

from app.engines.data_engine import DataTransformer, TransformError

#: A rules table in miniature, with all three cell shapes and both spellings
#: of "unconstrained" that a real file mixes.
RULES = pd.DataFrame([
    {"ID": 1, "account_type": [],            "aci": []},            # both open
    {"ID": 2, "account_type": ["R", "D"],    "aci": ["B"]},          # both named
    {"ID": 3, "account_type": ["S"],         "aci": ["B"]},          # wrong type
    {"ID": 4, "account_type": ["R"],         "aci": ["A", "C"]},     # wrong aci
    {"ID": 5, "account_type": [],            "aci": ["B", "C"]},     # open type
    {"ID": 6, "account_type": ["R"],         "aci": []},             # open aci
    {"ID": 7, "account_type": "R",           "aci": "B"},            # scalars
    {"ID": 8, "account_type": "['R', 'D']",  "aci": "['B']"},        # stringified
    {"ID": 9, "account_type": None,          "aci": None},           # null
])


def _match(**selectors):
    out, note = DataTransformer.match_rules(
        RULES, {"op": "match_rules", "selectors": selectors})
    return sorted(out["ID"].tolist()), note


def test_an_unset_constraint_admits_everything():
    """The whole operation, and the one thing the failing run got backwards."""
    ids, _ = _match(account_type="R", aci="B")
    assert ids == [1, 2, 5, 6, 7, 8, 9], ids


def test_a_named_constraint_still_excludes():
    """NON-VACUITY. If "empty admits everything" were implemented as "admit
    everything", this op would be a no-op wearing a useful name -- and the
    wrong answer it produced would be the whole table."""
    ids, _ = _match(account_type="S", aci="B")
    # 3 names S; 1, 5 and 9 are open on account_type; 6 is open on aci but
    # names R, so it is out.
    assert 3 in ids
    assert 2 not in ids and 4 not in ids and 6 not in ids


def test_a_stringified_list_is_a_list():
    """A JSON rules file that has been through CSV once has string cells where
    the original had lists. An op that handled only real lists would work on
    the file and fail on its own export."""
    ids, _ = _match(account_type="D", aci="B")
    assert 8 in ids, "the stringified ['R', 'D'] was not read as a list"
    assert 2 in ids


def test_a_scalar_cell_matches_on_equality():
    ids, _ = _match(account_type="R", aci="B")
    assert 7 in ids
    ids, _ = _match(account_type="X", aci="B")
    assert 7 not in ids


def test_the_note_says_how_much_was_unconstrained():
    """The figure the failing run could not see about itself: an answer that is
    mostly wildcard-driven reads very differently from a real selection."""
    _, note = _match(account_type="R", aci="B")
    assert "unconstrained by account_type" in note
    assert "of 9 rule(s) apply" in note


def test_a_near_total_match_is_called_out():
    """A selector no rule scopes on keeps almost everything, and reporting that
    as a match is how a whole table passes for a specific answer."""
    wide = pd.DataFrame([{"ID": i, "scope": []} for i in range(20)])
    _, note = DataTransformer.match_rules(
        wide, {"op": "match_rules", "selectors": {"scope": "anything"}})
    assert "100%" in note and "no rule actually scopes on" in note


# ---------------------------------------------------------------------------
# The wire, and the refusals
# ---------------------------------------------------------------------------
def test_selectors_survive_the_pairs_wire_shape():
    """`selectors` is a free-form column -> value map, and `_need_mapping`'s own
    docstring records why that cannot cross as an object: a closed-object schema
    profile DROPS it. Read with `op.get` it would have worked on one provider
    and silently received {} on another -- and an empty selector set matches the
    whole table, so the failure would have been a confident answer of
    everything."""
    out, _ = DataTransformer.match_rules(RULES, {
        "op": "match_rules",
        "selectors": [{"column": "account_type", "value": "R"},
                      {"column": "aci", "value": "B"}],
    })
    assert sorted(out["ID"].tolist()) == [1, 2, 5, 6, 7, 8, 9]


def test_no_selectors_is_refused_not_treated_as_match_everything():
    with pytest.raises(TransformError) as e:
        DataTransformer.match_rules(RULES, {"op": "match_rules"})
    assert "selectors" in str(e.value)


def test_a_column_that_is_not_there_is_named():
    with pytest.raises(TransformError) as e:
        DataTransformer.match_rules(
            RULES, {"op": "match_rules", "selectors": {"nope": "R"}})
    assert "nope" in str(e.value)
    # And it says what the file DOES have, so the repair is not a guess.
    assert "account_type" in str(e.value)


def test_it_is_a_registered_op():
    """An op nothing can reach is not an op."""
    from app.engines.data_engine import OP_NAMES, _op_signatures

    assert "match_rules" in OP_NAMES
    assert _op_signatures()["match_rules"]["required"] == ("selectors",)
