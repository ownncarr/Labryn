"""The prompt promises the arguments on demand. The harness has to hand them over.

`_ONE_LINE_NOTE` is printed under every compressed tool, on every turn that
compresses anything, and it says:

    "Tools on one line are callable but not specified here ... Call one anyway
     and the harness replies with exactly the arguments it wants."

IT DID NOT. It replied with whichever single argument its first guard happened
to miss:

    read_page -> "read_page needs 'url'."
    edit_file -> "WorkspacePathError: path is required"

so the model supplied that one, was refused for the next, and paid a step per
argument.

MEASURED, BLADE `reading` on gpt-oss-20b. On a dataset turn, `read_page`,
`reproduce`, `edit_file` and `list_files` are all compressed -- and across runs
3 to 8 EVERY failed step was a call to one of those four. Run 8 spent four of
its seven steps on `edit_file` and never learnt that it takes `old_string` and
`new_string` at all, because nothing ever told it.

Nothing is authored to fix this: `TOOL_CATALOGUE` is parsed from the same
SYSTEM_RULES that the expanded block is rendered from, so the reply is exactly
what the prompt would have shown had the tool not been compressed.
"""
import pytest

from app.engines.agent_loop import (
    ACTION_SCHEMA, TOOL_CATALOGUE, reachable_tools, specification_of,
)

DATASET = "data/reading.csv"


def _compressed_on_a_dataset_turn():
    reachable = reachable_tools(
        ACTION_SCHEMA["properties"]["tool"]["enum"],
        dataset_path=DATASET, affordance_block="",
    )
    return {name for name, _ in TOOL_CATALOGUE} - set(reachable)


def test_the_four_tools_the_runs_died_on_are_compressed():
    """The premise, asserted rather than assumed.

    If these ever become reachable on a dataset turn this test fails and the
    whole file needs rereading -- it would mean the measured runs were failing
    for some other reason.
    """
    compressed = _compressed_on_a_dataset_turn()
    for tool in ("read_page", "reproduce", "edit_file", "list_files"):
        assert tool in compressed, f"{tool} is no longer compressed on a dataset turn"


@pytest.mark.parametrize("tool", ["read_page", "reproduce", "edit_file", "list_files"])
def test_every_compressed_tool_can_answer_for_itself(tool):
    assert specification_of(tool), f"{tool} has no specification to hand back"


def test_the_measured_tool_names_every_argument():
    """`edit_file` cost four steps because only `path` was ever named."""
    spec = specification_of("edit_file")
    for arg in ("path", "old_string", "new_string"):
        assert arg in spec, f"{arg} missing from the reply the model is promised"


def test_every_tool_in_the_catalogue_has_a_specification():
    """Derived, not listed. A tool added tomorrow answers for itself too."""
    missing = [name for name, _ in TOOL_CATALOGUE if not specification_of(name)]
    assert not missing, missing


def test_the_specification_is_the_catalogue_verbatim():
    """It must be the SAME text an uncompressed turn shows.

    Authoring a second, shorter version here is how the two drift until the
    reply describes arguments the tool no longer takes.
    """
    for name, block in TOOL_CATALOGUE:
        assert specification_of(name) == "\n".join(str(l) for l in block).rstrip()


def test_an_unknown_tool_yields_nothing_rather_than_guessing():
    """FAILS CLOSED. An empty string appends nothing; a guess would describe
    arguments that do not exist."""
    assert specification_of("no_such_tool") == ""
    assert specification_of("") == ""
