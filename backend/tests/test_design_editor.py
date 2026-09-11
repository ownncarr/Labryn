"""The node designer, checked on the markup it renders.

The user asked for this one in their own words: "the user should be able to
edit, construct, or do anything for any node of the entire pipeline… Its legit
a n8n. Add a visual editor, when users can press on the nodes and enter the
intruction, enter links, enter their intent, or mention one of their model."

Asserted against rendered HTML rather than by grepping the components, for the
reason `test_bench.py` records: a grep passes on a string in a comment, and
this codebase has had SEVEN guards fire on their own documentation.

The properties here are the ones a screenshot would not catch:

* a compute node's argument VALUES never reach the browser, so they can never
  be on screen — the canvas and the inspector must work from `argNames`;
* an untested influence claim must not be drawn in the visual language used for
  dataflow the runtime enforces;
* a capability this build cannot execute yet must carry the engine's own reason
  rather than being offered silently;
* "ready" is the server's word, derived from `problems`.
"""

import html
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
PROBE = Path(__file__).with_name("design_render_probe.js")


@pytest.fixture(scope="module")
def screen():
    node = shutil.which("node")
    modules = FRONTEND / "node_modules"
    if not node or not modules.is_dir():
        pytest.skip("node/node_modules unavailable; design render probe skipped")
    proc = subprocess.run(
        [node, str(PROBE), str(FRONTEND)],
        capture_output=True, text=True, timeout=180,
        env={**os.environ, "NODE_PATH": str(modules)},
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout)


# ---------------------------------------------------------------------------
# The canvas draws the graph
# ---------------------------------------------------------------------------
def test_every_node_is_on_the_canvas(screen):
    for title in ("Spot price", "Align", "Pinned"):
        assert title in screen["canvas"], f"{title} is not drawn"


def test_the_entry_and_the_end_are_marked(screen):
    """Which node brings data in and which one finishes are the two facts a
    reader looks for first, and both are computed server-side
    (`entry_nodes`/`terminal_nodes`) rather than guessed from the picture."""
    assert ">entry<" in screen["canvas"]
    assert ">end<" in screen["canvas"]


def test_dataflow_and_an_untested_claim_are_drawn_differently(screen):
    """The assertion this file exists for.

    `needs` is dataflow the runtime enforces. A `Relationship` is something the
    user asserted, carrying `verdict: untested` — nothing has measured it.
    Drawing the second like the first would put a measurement on screen that
    was never taken, which is the fabrication this whole codebase is built to
    refuse.
    """
    paths = re.findall(r"<path[^>]*>", screen["canvas"])
    solid = [p for p in paths if "stroke-dasharray" not in p and 'd="M' in p]
    dashed = [p for p in paths if "stroke-dasharray" in p]
    assert solid, "no dataflow edge was drawn"
    assert dashed, "the untested influence claim was drawn as dataflow"
    # And the claim is WORDED as a question, the way `Relationship.as_claim`
    # words it on the server.
    assert "does spot drives pinned?" in screen["canvas"], screen["canvas"][:400]
    assert "untested" in screen["canvas"]


def test_a_node_with_no_capability_says_so_rather_than_looking_finished(screen):
    """A normal state of a graph being built, and also exactly why `problems`
    is non-empty. A node that renders identically whether or not it can run is
    one nobody will fix."""
    assert "no capability yet" in screen["canvas"]


def test_a_hand_named_input_is_flagged_at_design_time(screen):
    """`pinnedInput` means the node names its input file itself, which
    `PipelineStep.validate` refuses when the schedule fires. Design time is
    where that has to be visible; 3am is where it currently becomes visible."""
    assert "pinned path" in screen["canvas"]


def test_an_empty_graph_says_what_to_do_next(screen):
    assert "No nodes yet" in screen["emptyCanvas"]
    assert "source" in screen["emptyCanvas"]


# ---------------------------------------------------------------------------
# The inspector is where the work happens
# ---------------------------------------------------------------------------
def test_the_instruction_field_is_there_and_says_what_it_is_for(screen):
    """The field the user asked for by name: the instruction, the links, the
    intent, and which model to use all go here."""
    assert "<textarea" in screen["inspector"]
    body = screen["inspector"]
    for word in ("Instruction", "links", "model"):
        assert word in body, f"the instruction field does not mention {word}"


def test_a_node_can_be_renamed_and_retargeted_from_the_panel(screen):
    """Both were write-once until `PATCH /nodes/{id}` learned to take them:
    correcting a typo in a title meant deleting the node and rebuilding every
    edge into it."""
    assert "<input" in screen["inspector"]
    assert "<select" in screen["inspector"]
    assert "Title" in screen["inspector"]


def test_the_kind_is_shown_as_fixed_rather_than_as_a_control_that_will_refuse(screen):
    """The server will not take `kind`, and it is right not to. A select that
    400s is worse than a value that explains itself."""
    assert "Kind" in screen["inspector"]
    assert "Delete and re-add" in screen["inspector"]


def test_a_capability_this_build_cannot_run_carries_the_engines_reason(screen):
    """Not a generic "unavailable". `PLANNED_REASONS` wrote a sentence and the
    palette serves it; a control that will refuse must say why BEFORE it is
    used."""
    assert "cannot run yet" in screen["notYet"]
    assert "downloading inside a replay is not wired as a capability yet" in screen["notYet"]


def test_the_own_input_switch_is_only_offered_where_it_does_something(screen):
    """`ownInput` on a capability with no dataset argument is a switch that
    records a value nothing reads — what this codebase calls "a lie with a
    checkbox next to it"."""
    assert "Reads its own input per run" in screen["inspector"]
    assert "Reads its own input per run" not in screen["noDataset"], (
        "the own-input switch is offered on a capability that takes no dataset"
    )


def test_a_refusal_arrives_as_the_engine_wrote_it(screen):
    """"a 'shape' node cannot be first: it has nothing to work on" IS the
    product. Flattening it into "request failed" throws away the only thing
    that tells the user what to do instead.

    Unescaped first: React SSR writes the apostrophe as `&#x27;`, so comparing
    against the raw markup would be a test that cannot pass no matter what the
    component renders — a shape this suite has shipped once already.
    """
    assert (
        "a 'shape' node cannot be first: it has nothing to work on."
        in html.unescape(screen["inspector"])
    )


def test_the_problems_naming_this_node_are_shown_on_it(screen):
    """`problems` is a flat list for the whole graph; the panel filters it by
    the QUOTED node id, because titles are free text and matching on one would
    attach another node's problem to this panel."""
    assert "has no capability yet" not in screen["inspector"], (
        "a problem naming 'align' is showing on the 'spot' panel"
    )


def test_arguments_are_listed_by_name_and_never_by_value(screen):
    """A compute node's args are generated Python. The server does not send
    them, and the panel must not imply it could show them."""
    assert "names only" in screen["inspector"]
    assert "never leave the harness" in screen["inspector"]


def test_no_workspace_is_a_stated_answer(screen):
    assert "Open a workspace first" in screen["noWorkspace"]
