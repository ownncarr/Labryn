"""Paging a structured file is legitimate per step and fatal in aggregate.

MEASURED, DABstep 1871 -- a task whose historical failure is already recorded in
`agent_loop`'s own grounding-gate comment. Eight of its ten steps were
`read_file`, paging `fees.json` (531 KB) and `merchant_data.json`:

    0 profile_dataset  ok=True
    1 read_file        ok=True   [ { "ID":1, "card_scheme":"TransactPlus", ...
    2 read_file        ok=True   "fixed_amount":0.13, "rate":68, ...
    ...
    9 read_file        ok=True
    STATUS: partial budget_partial        578,243 tokens

EVERY GUARD WAS RIGHT TO STAY SILENT, which is what makes this a real gap and
not a missing case in an existing rule:

  * the barren-step guard asks whether the step produced anything. Every one of
    these returned real content.
  * the re-read note asks whether bytes already in front of the model were asked
    for again. None were -- and `test_reread_is_not_progress` deliberately
    establishes that reaching PAST a cut is not a repeat, because paging a long
    document is how you read a long document.
  * the grounding gate asks whether the run ever grounded. It had, at step 0.

Each step was progress by every per-step measure the harness owns. The aggregate
killed the run: the finish turn had grown to need 60,197 tokens and only 18,746
were left.

The claim here is different from all three: not "this step did nothing", not
"you already have these bytes", but "this FILE is one a script can answer in a
single step, and you are spending the run reading it instead". DABstep 1464
answered the same family of question by loading the whole file in ONE
`run_python` step and produced all 416 expected ids exactly -- so the route this
names is the one that demonstrably works.

Every test here invokes the code. None reads source text.
"""
import pytest

from app.engines.agent_loop import AgentLoop, Step, _PAGES_BEFORE_A_SCRIPT
from app.engines.run_state import RunState


def _read(i, path, ok=True):
    return Step(index=i, thought="", tool="read_file", args={"path": path},
                observation="[ { ... } ]", ok=ok, duration_sec=0.0)


@pytest.fixture
def loop():
    lp = AgentLoop.__new__(AgentLoop)
    lp.state = RunState()
    lp.project_id = "t"
    return lp


def _pages(loop, path, n):
    loop.state.steps_so_far = [_read(i, path) for i in range(n)]


# ---------------------------------------------------------------------------
# It fires on the shape that killed 1871
# ---------------------------------------------------------------------------
def test_the_fourth_page_of_a_json_file_is_refused(loop):
    _pages(loop, "data/fees.json", _PAGES_BEFORE_A_SCRIPT)
    said = loop._paging_instead_of_querying("data/fees.json")
    assert said, "the run was paging a queryable file and nothing stopped it"
    assert "fees.json" in said
    assert "run_python" in said, "a refusal must name the route that works"
    assert str(_PAGES_BEFORE_A_SCRIPT) in said, "it must say how many it counted"


def test_orientation_is_not_a_strategy(loop):
    """Two pages is looking; the fourth is a plan. Do not refuse the first few.

    A run that reads the head of a file to learn its shape and then writes a
    script is doing exactly the right thing, and a guard that fired on page one
    would stop it.
    """
    for n in range(_PAGES_BEFORE_A_SCRIPT):
        _pages(loop, "data/fees.json", n)
        assert loop._paging_instead_of_querying("data/fees.json") == "", n


def test_it_counts_pages_of_THIS_file_not_of_any_file(loop):
    """Reading three different files is breadth, not paging."""
    loop.state.steps_so_far = [_read(0, "a.json"), _read(1, "b.json"),
                               _read(2, "c.json")]
    assert loop._paging_instead_of_querying("d.json") == ""


def test_a_failed_read_is_not_a_page(loop):
    loop.state.steps_so_far = [_read(i, "data/fees.json", ok=False)
                               for i in range(5)]
    assert loop._paging_instead_of_querying("data/fees.json") == ""


def test_a_different_spelling_of_the_same_file_still_counts(loop):
    """`fees.json` and `data/fees.json` are one file being paged."""
    loop.state.steps_so_far = [_read(0, "fees.json"),
                               _read(1, "data/fees.json"),
                               _read(2, "./data/fees.json")]
    assert loop._paging_instead_of_querying("workspace/p/data/fees.json")


# ---------------------------------------------------------------------------
# It stays out of the way of everything else
# ---------------------------------------------------------------------------
def test_prose_is_never_refused_however_many_pages(loop):
    """You read a paper by paging it. There is no script that answers a PDF.

    This is the control that keeps the guard honest: the claim is about the
    FILE's queryability, not about the number of reads, so a long document must
    survive any number of them.
    """
    for path in ("paper.pdf", "notes.md", "README.txt", "transcript.log"):
        loop.state.steps_so_far = [_read(i, path) for i in range(12)]
        assert loop._paging_instead_of_querying(path) == "", path


def test_it_does_not_name_a_route_the_run_cannot_take(loop):
    """Refusing a read while `run_python` is unreachable would be a trap.

    The grounding gate can narrow the offered tools to a set that excludes
    scripting. Telling a run to use a tool it has not been offered leaves it no
    legal move at all.
    """
    _pages(loop, "data/fees.json", 6)
    loop.state.reachable_this_turn = frozenset({"read_file", "finish"})
    assert loop._paging_instead_of_querying("data/fees.json") == ""

    loop.state.reachable_this_turn = frozenset({"read_file", "run_python"})
    assert loop._paging_instead_of_querying("data/fees.json")


def test_an_unknown_reachable_set_does_not_block_the_guard(loop):
    """None means no turn has computed an offer yet -- not "nothing is offered".

    Reading it as "nothing is offered" would silently disable the guard on the
    first turn of every run.
    """
    _pages(loop, "data/fees.json", 6)
    loop.state.reachable_this_turn = None
    assert loop._paging_instead_of_querying("data/fees.json")


# ---------------------------------------------------------------------------
# The refusal is classified, or the circling guard cannot see it
# ---------------------------------------------------------------------------
def test_the_refusal_is_classified():
    """An unmapped error class is exempt from the guard that bounds repetition.

    `classify` returns None for a name it does not know, and the circling
    selector counts only attempts whose kind is not None.
    """
    from app.engines import recovery as rec

    assert rec.classify("PagingInsteadOfQuerying") is rec.ErrorClass.RETRYABLE_MODIFIED


# ---------------------------------------------------------------------------
# It must not send the run to the one route that cannot be cited
# ---------------------------------------------------------------------------
def test_the_grounded_routes_are_named_before_the_scripted_one(loop):
    """IT NAMED ONLY `run_python`, WHICH DOES NOT GROUND.

    `_GROUNDING_TOOLS` excludes it, and `_inspect_rows` exists because of what
    that costs: "the agent fell to `run_python` -- eight calls in one 18-step
    run -- printing values that then could not be cited, because a figure a
    script prints is the model's word."

    So the refusal pushed a complying run into the exact failure another tool
    was built to prevent. Both grounded tools read every suffix this guard
    covers, so there is no shape that needs the scripted route first.
    """
    from app.engines.agent_loop import _GROUNDING_TOOLS

    assert "run_python" not in _GROUNDING_TOOLS, "premise: it does not ground"
    _pages(loop, "data/fees.json", _PAGES_BEFORE_A_SCRIPT)
    said = loop._paging_instead_of_querying("data/fees.json")

    for tool in ("transform_data", "inspect_rows"):
        assert tool in _GROUNDING_TOOLS
        assert tool in said, f"the refusal never mentions {tool}"
        assert said.index(tool) < said.index("run_python"), (
            f"{tool} grounds and run_python does not; naming the scripted "
            f"route first is how the run ends up unable to cite its own figure")
    flat = " ".join(said.split())
    assert "not a measurement" in flat, (
        "a run told to use run_python must be told a printed figure is not a "
        "MEASUREMENT, or it will cite one; calling it merely 'not a result' "
        "says nothing about whether it can be cited")
    assert "read back" in flat, (
        "and it must name the way out: written to a file and read back")


def test_a_rules_table_is_named_where_the_mistake_is_made(loop):
    """`match_rules` "exists precisely for this and is almost never chosen".

    DABstep 1273 and 1464 both died on it: `filter` reads an empty cell as a
    value that fails the test, while in a rules table it means the rule is not
    scoped by that column. The refusal is one of the few places the run is
    already being told to switch tools, so it costs nothing to say which op.
    """
    _pages(loop, "data/fees.json", _PAGES_BEFORE_A_SCRIPT)
    said = loop._paging_instead_of_querying("data/fees.json")
    flat = " ".join(said.split())
    assert "match_rules" in flat
    assert "NOT SCOPED" in flat
    # Naming the op without saying what goes wrong is what the affordance block
    # and the tool description already did, and "two models of very different
    # sizes ignored both". The refusal has to state the failure: `filter` reads
    # the empty cell as a value, and the row is dropped.
    assert "fails the test" in flat, (
        "it names match_rules but never says what `filter` does wrong, which is "
        "the advice that was already measured not to work")
    assert "filter" in flat


def test_an_unreachable_route_is_never_named(loop):
    """The guard's own rule: naming a route the run cannot take is a trap."""
    _pages(loop, "data/fees.json", _PAGES_BEFORE_A_SCRIPT)
    loop.state.reachable_this_turn = {"read_file", "inspect_rows"}
    said = loop._paging_instead_of_querying("data/fees.json")
    assert said
    assert "inspect_rows" in said
    assert "transform_data" not in said
    assert "run_python" not in said


def test_it_stays_silent_when_no_route_at_all_is_reachable(loop):
    """Refusing a read while offering nothing instead is a dead end, not a
    redirection -- the run would have no move left."""
    _pages(loop, "data/fees.json", _PAGES_BEFORE_A_SCRIPT)
    loop.state.reachable_this_turn = {"read_file", "finish"}
    assert loop._paging_instead_of_querying("data/fees.json") == ""
