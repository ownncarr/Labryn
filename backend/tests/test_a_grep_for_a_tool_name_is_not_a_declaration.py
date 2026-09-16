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


def test_no_tool_is_offered_on_a_dataset_turn_with_nothing_it_accepts():
    """PIN THE PREMISE -- and the premise turned out to have a cause.

    This read `_tool_branch("query_graph", DATASET) == (set(), set())`, pinning
    the one tool whose empty branch made the guard above two vacuous truths.
    `query_graph` now accepts `target` and `why`, and the reason it did not is
    the defect rather than a design: the TOOLS block wrote its signature
    `query_graph(target|column|why)` while `_property_owners` splits a signature
    on COMMAS, so that parsed as ONE argument named "target|column|why" and all
    three real ones were owned by nobody. The 30 false routes into `query_graph`
    were downstream of a typo in a signature.

    So the premise is now asked of EVERY tool instead of pinned on one. An empty
    branch anywhere re-opens exactly the same hole, and this is the shape of
    assertion that would have found this one.
    """
    offered = {t: _tool_branch(t, DATASET) for t in TOOLS}
    argumentless = sorted(t for t, b in offered.items() if b is not None and not b[0])
    assert not argumentless, (
        f"{argumentless} are offered with nothing they accept, which makes "
        f"`_tool_named_in_payload`'s residue guard vacuous for them")
    # NON-VACUITY: this turn must actually offer tools, or the loop above
    # asserts nothing at all.
    assert sum(b is not None for b in offered.values()) >= 10, offered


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
