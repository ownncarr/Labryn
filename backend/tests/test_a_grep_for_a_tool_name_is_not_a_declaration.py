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


def test_a_tool_with_nothing_it_accepts_cannot_be_REACHED_by_naming_it():
    """THE HAZARD ITSELF, not a proxy for it -- and the proxy had gone stale.

    This asserted that NO tool is offered with an empty branch, because an
    empty branch made `_tool_named_in_payload`'s residue guard two vacuous
    truths. That was the right shape when only reachable tools got branches.
    Handing `_as_union` the whole enum gives EVERY tool one, so
    `knowledge_context` -- which genuinely takes no arguments -- now has
    `(set(), set())` and the old assertion went red.

    NOTHING IN `app/` NEEDED FIXING, AND THAT IS WHY THE TEST CHANGED RATHER
    THAN THE CODE. Making an argumentless tool accept an argument it does not
    need, to satisfy a test, is the tail wagging the dog. MEASURED: all three
    grep payloads below return "" today, and the guard that stops them is not
    the branch at all --

        residue = {k for k, v in args.items() if str(v) not in named}
        if not residue:
            return ""

    `meaningful_args` drops `tool`, so `{"tool": "search_files", "regex":
    "knowledge_context"}` leaves NO residue and the early return fires. Any
    payload that does leave residue then fails `residue <= accepted`, because
    `accepted` is empty. Two independent conditions, and an empty branch is no
    longer sufficient to open the hole.

    *Mutant:* delete `if not residue: return ""`. The old assertion could not
    see that -- it watched a correlate. This drives the router.

    ITS SIBLING BELOW ALREADY KILLS THAT MUTANT on two tools NAMED BY HAND.
    What this adds is the class: the argumentless set is DERIVED, so a tool
    that acquires an empty branch next month is covered without anyone
    remembering to add a parametrize case. Enumerated-versus-derived is the
    distinction this council exists for, and it is the only reason to keep two
    tests that fail together today.

    MEASURED, the incident: 32 false routes on a dataset turn, 30 into
    `query_graph`, and they SUCCEEDED -- a model grepping the workspace for the
    name of a tool it does not understand had its search answered by running the
    thing searched for.
    """
    offered = {t: _tool_branch(t, DATASET) for t in TOOLS}
    assert sum(b is not None for b in offered.values()) >= 10, offered
    argumentless = sorted(t for t, b in offered.items() if b is not None and not b[0])
    assert argumentless, (
        "premise: no tool has an empty branch any more, so this test is "
        "asserting nothing. Delete it rather than keeping it as decoration.")

    for tool in argumentless:
        for declared, key in (("search_files", "regex"), ("list_files", "pattern"),
                              ("read_file", "path")):
            payload = {"tool": declared, key: tool}
            assert _tool_named_in_payload(payload, DATASET) == "", (
                f"grepping for {tool!r} reads as a declaration of it")
            assert _tool_that_can_run(payload, declared, DATASET) == declared, (
                f"a search for {tool!r} was answered by RUNNING {tool!r}")


def test_a_real_declaration_with_a_real_residue_still_routes():
    """NON-VACUITY for the test above.

    "Never route anything" passes every assertion up there. The measured true
    case has a real residue -- `{"action": "read_file", "path": "..."}` leaves
    `path`, which is what `read_file` requires -- so demanding one costs it
    nothing, and this is the test that proves the demand did not cost it.
    """
    assert _tool_named_in_payload(
        {"action": "read_file", "path": "data/codebook.md"}, DATASET) == "read_file"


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
