""""The residue must fit" proves nothing when there is no residue.

`_tool_named_in_payload` routes an action to a tool whose name it finds in some
OTHER key's value, guarded by "and the rest of the payload must be a call that
tool can run". For a tool that requires nothing and accepts nothing, that guard
is two vacuous truths: `set() <= accepted` and `required <= set()`.

MEASURED: 32 false routes on a dataset turn, 30 of them into `query_graph`
(whose branch there is `(set(), set())`), and they SUCCEEDED -- a model grepping
the workspace for the name of a tool it does not understand had its search
answered by running the thing searched for.

    {"tool": "search_files", "regex": "query_graph"}       -> ran query_graph
    {"tool": "list_files", "pattern": "query_graph"}       -> ran query_graph
    {"tool": "test_precedence", "feature": "train_model"}  -> ran train_model

Nothing here asserts on source text: every case calls the router.
"""
import pytest

from app.engines.agent_loop import (
    ACTION_SCHEMA, _tool_branch, _tool_named_in_payload, _tool_that_can_run,
)

DATASET = "data/reading.csv"
TOOLS = sorted(ACTION_SCHEMA["properties"]["tool"]["enum"])


def test_the_hole_is_real_and_is_where_it_was_said_to_be():
    """PIN THE PREMISE. If `query_graph` ever gains an argument on a dataset
    turn this test fails loudly rather than the suite quietly proving nothing.
    """
    assert _tool_branch("query_graph", DATASET) == (set(), set())


@pytest.mark.parametrize("declared,key,value", [
    ("search_files", "regex", "query_graph"),
    ("list_files", "pattern", "query_graph"),
    ("test_precedence", "feature", "train_model"),
])
def test_a_tool_name_used_as_a_search_term_is_not_routed(declared, key, value):
    assert _tool_named_in_payload({"tool": declared, key: value}, DATASET) == ""
    assert _tool_that_can_run({"tool": declared, key: value}, declared, DATASET) == declared


def test_no_single_argument_payload_routes_anywhere():
    """THE WHOLE CLASS, DERIVED. Every tool name, in a key belonging to some
    other tool, with nothing else in the payload: none of them may route.
    """
    routed = [
        (name, key) for name in TOOLS
        for key in ("regex", "pattern", "feature", "query", "value", "code")
        if _tool_named_in_payload({key: name}, DATASET)
    ]
    assert routed == [], f"a bare name still routes: {routed}"


def test_the_measured_true_case_still_routes():
    """NON-VACUITY. The BLADE `reading` failure this router exists for has a
    real residue (`path`), so requiring one costs it nothing."""
    assert _tool_that_can_run(
        {"action": "read_file", "path": "data/codebook.md"}, "read_page", DATASET
    ) == "read_file"


def test_an_empty_argument_does_not_manufacture_a_residue():
    """`meaningful_args` drops `""`/null, so padding the payload with one
    cannot buy the evidence the guard now requires."""
    assert _tool_named_in_payload(
        {"tool": "search_files", "regex": "query_graph", "path": ""}, DATASET) == ""
    assert _tool_named_in_payload(
        {"tool": "search_files", "regex": "query_graph", "path": None}, DATASET) == ""
