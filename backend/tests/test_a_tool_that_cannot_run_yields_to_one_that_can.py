"""The model named its tool in the wrong key, and the harness ran the other one.

MEASURED, BLADE `reading` on gpt-oss-20b, IDENTICALLY IN 4 OF 4 RUNS. The model
emitted a harmony envelope addressed `to=read_page` wrapped around the body

    {"action": "read_file", "path": "data/codebook.md"}

`client._structured` fills a missing `tool` from that envelope, so the call ran
as `read_page` and was refused -- "read_page needs 'url'". The run then repeated
it, put the path in `url` (refused, not https), invented a
raw.githubusercontent.com URL (404), repeated that twice, and died at its step
ceiling. Six steps, zero measurements, over a file sitting in the workspace.

Every fact needed to route it was in the payload: `read_file` is a real tool
name, `path` is what `read_file` requires, and `read_page` neither accepts
`path` nor was offered this turn at all.

THE RULE IS NARROW ON PURPOSE. It fires only when the declared tool CANNOT run
as called, and only when the payload names exactly one tool that CAN. A working
call is never re-routed, because running something the model did not ask for is
worse than the refusal this replaces.
"""
import pytest

from app.engines.agent_loop import (
    ACTION_SCHEMA, _tool_branch, _tool_named_in_payload, _tool_that_can_run,
)

DATASET = "data/reading.csv"


def test_the_measured_call_is_routed_to_the_tool_it_named():
    """The failure, pinned to its own payload."""
    action = {"action": "read_file", "path": "data/codebook.md"}
    assert _tool_that_can_run(action, "read_page", DATASET) == "read_file"


def test_an_unreachable_tool_is_not_a_reason_to_stop_looking():
    """REGRESSION, self-inflicted. The first version returned early when the
    declared tool had no branch -- and "not offered this turn" is the strongest
    evidence a call will not work, not a reason to stop looking.

    `read_page` IS NO LONGER AN EXAMPLE OF THAT, and the reason is an
    improvement rather than a regression. This test pinned
    `_tool_branch("read_page", DATASET) is None`, true while only reachable
    tools got a branch. Handing `_as_union` the whole enum gave every tool its
    own branch -- MEASURED: 30 of 30 have one, on a dataset turn, a document
    turn and a turn with no dataset at all -- because a tool the model can name
    must be shown its argument contract.

    So the measured `read_page` case now routes through the OTHER door: the
    branch exists and requires `url`, the payload has none, so it cannot run as
    called. Same verdict, stronger basis -- "you did not supply what it
    requires" beats "it was not offered".

    THE `branch is None` DOOR IS STILL REACHABLE and still needs the guard, so
    the premise moves to a name that really has no branch: one the model
    invented. That is the live source of an unbranched tool now, and pinning it
    on a real tool would have quietly stopped testing anything.
    """
    assert _tool_branch("read_page", DATASET) is not None, (
        "every tool in the enum is supposed to have a branch now")
    assert _tool_branch("not_a_real_tool", DATASET) is None, (
        "premise: this is the case where the early return used to fire")

    # The invented name: no branch at all.
    assert _tool_that_can_run(
        {"action": "read_file", "path": "x.csv"}, "not_a_real_tool",
        DATASET) == "read_file"
    # And the measured BLADE `reading` payload, through the requirements door.
    assert _tool_that_can_run(
        {"action": "read_file", "path": "x.csv"}, "read_page", DATASET) == "read_file"


# --------------------------------------------------------------------------
# NON-VACUITY. Re-routing a call that would have worked is a worse bug than the
# one this fixes, so most of these check that nothing happens.
# --------------------------------------------------------------------------

def test_a_working_call_is_never_rerouted():
    assert _tool_that_can_run({"path": "d.csv"}, "read_file", "d.csv") == "read_file"


def test_a_call_naming_nothing_keeps_its_refusal():
    """No tool named means no candidate, and the original refusal stands --
    which is the right answer when the harness genuinely cannot tell."""
    assert _tool_that_can_run({"url": "https://x.com"}, "read_page", "d.csv") == "read_page"


def test_a_genuine_action_value_is_not_a_tool_name():
    """`action` really belongs to `design_pipeline` and `outliers`.

    Their values -- show/add_node/connect, clip/remove/flag -- are checked
    against the tool enum here rather than assumed, so this test fails the day
    a tool is named after one of them.
    """
    enum = set(ACTION_SCHEMA["properties"]["tool"]["enum"])
    for value in ("show", "add_node", "connect", "relate", "record_verdict",
                  "remove_node", "set_objective", "promote", "credentials",
                  "clip", "remove", "flag"):
        assert value not in enum, f"{value!r} is now a tool name; this rule needs revisiting"


def test_two_named_tools_refuse_rather_than_pick():
    """UNIQUE OR NOTHING. A guess between two is a call the model never made."""
    assert _tool_named_in_payload(
        {"action": "read_file", "kind": "profile_dataset", "path": "x"}, DATASET) == ""


def test_a_named_tool_that_cannot_run_on_the_residue_is_refused():
    """Naming `read_file` while supplying only a `url` is not a `read_file`
    call. Routing it would trade one unrunnable call for another and hide the
    reason."""
    assert _tool_named_in_payload(
        {"action": "read_file", "url": "https://x.com"}, DATASET) == ""


def test_the_tool_key_itself_is_never_read_as_a_declaration():
    """Otherwise every ordinary call would look like it names a tool."""
    assert _tool_named_in_payload({"tool": "read_file", "path": "x.csv"}, DATASET) == ""


def test_an_empty_payload_names_nothing():
    assert _tool_named_in_payload({}, DATASET) == ""
    assert _tool_named_in_payload(None, DATASET) == ""


@pytest.mark.parametrize("key", ["action", "name", "function", "kind", "operation"])
def test_any_key_may_carry_the_declaration(key):
    """The VALUE is read, not the key.

    Models put the tool name in whichever key the API they were trained against
    used. A key list would go stale silently; the tool enum cannot.
    """
    assert _tool_that_can_run(
        {key: "read_file", "path": "data/codebook.md"}, "read_page", DATASET) == "read_file"
