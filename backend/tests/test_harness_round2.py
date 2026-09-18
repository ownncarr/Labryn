"""Two harness invariants that were asserted in prose and false in code.

Both checks below FAIL on the code as it stood before this round. That is the
whole point of them: a check that passes either way is a description of the
implementation, not a test of it.

1. THE ENUM/BRANCH INVARIANT. A tool the model may NAME is a tool whose
   argument contract it has been SHOWN. `compressed_action_schema` used to
   build one branch per REACHABLE tool and sweep the rest into a catch-all
   requiring nothing and offering ~33 shared nameplates. Measured over six live
   runs: 53 of 101 steps went to five tools that never succeeded once, 37 of
   them to `test_precedence`, and in all 37 the model sent neither `feature`
   nor `target` while sending `value_key` (publish_signal's) and `values_path`
   (reproduce's) instead. It was filling its action from the bag.

2. THE READING LEDGER'S PAGE WIDTH. `_reading_ledger` measured each page with
   the constant `MAX_OBSERVATION_CHARS` while `delivered` hands the model
   `observation_cap(window_tokens)`. On the live window those are 6,000 and
   28,600, so the ledger reported disjoint slices of a contiguous read and
   listed bytes the run was holding as UNREAD -- under a header telling it not
   to re-read what it has.
"""
import pytest

from app.engines import agent_loop
from app.engines.agent_loop import (
    ACTION_SCHEMA,
    AgentLoop,
    REQUIRED_ARGS,
    Step,
    compressed_action_schema,
    schema_properties,
)

TOOLS = [str(t) for t in ACTION_SCHEMA["properties"]["tool"]["enum"]]

#: The scenario the failures were measured in: a dataset is loaded and nothing
#: has established that this file has a clock in it, so `test_precedence` is
#: NOT reachable -- and was in the enum anyway.
def _unreachable_scenario() -> set[str]:
    reachable = agent_loop.reachable_tools(TOOLS, dataset_path="payments.csv")
    assert "test_precedence" not in reachable, (
        "this test is written for the state the failures were measured in: "
        "a dataset with no ordering affordance, where test_precedence is "
        "nameable but not reachable"
    )
    return reachable


def _branch_for(schema: dict, tool: str) -> dict:
    """The one branch whose discriminator admits exactly `tool`."""
    branches = schema.get("anyOf") or [schema]
    owning = [b for b in branches
              if tool in (b["properties"]["tool"].get("enum") or [])]
    assert len(owning) == 1, f"{tool} is in {len(owning)} branches, expected 1"
    return owning[0]


# ---------------------------------------------------------------- change 1


def test_every_tool_in_the_enum_declares_what_it_requires():
    """The invariant, stated over the whole enum rather than one example.

    FAILS BEFORE: every tool outside `reachable | _ALWAYS_PRECISE` shared the
    catch-all branch, whose `required` is `['thought', 'tool']`. That is the
    schema stating, in the only terms a constrained decoder reads, that
    `test_precedence` needs no arguments.

    `_ALWAYS_PRECISE` NO LONGER EXISTS, and this test is why it could go. It
    was a hand-kept set of tools promoted to a precise branch while compressed
    -- one name, `search_files`. Handing `_as_union` the whole enum made every
    tool precise, so the set selected nobody and selected it redundantly.
    MEASURED before the deletion: emptying it to `frozenset()` changed no test
    in this suite. The sentence above is kept rather than rewritten because it
    names the state this test was written against; deleting the record of what
    a guard replaced is how the next person reinvents it.
    """
    schema = compressed_action_schema(_unreachable_scenario())
    missing = {}
    for tool in TOOLS:
        branch = _branch_for(schema, tool)
        want = set(REQUIRED_ARGS.get(tool, ()))
        # A required argument the compression step dropped cannot be declared;
        # nothing drops one today, and if something starts to, this says so.
        want &= set(schema_properties(ACTION_SCHEMA))
        got = set(branch.get("required") or ())
        if not want <= got:
            missing[tool] = sorted(want - got)
    assert not missing, f"tools in the enum with no argument contract: {missing}"


def test_a_tool_is_not_offered_another_tools_arguments():
    """The bag is what the model filled from. There is no bag now.

    FAILS BEFORE: the catch-all carried every property owned by any compressed
    tool, so `test_precedence`'s branch offered `value_key` and `values_path` --
    the two keys 17 of the 37 measured calls actually sent.
    """
    schema = compressed_action_schema(_unreachable_scenario())
    branch = _branch_for(schema, "test_precedence")
    offered = set(branch["properties"]) - {"thought", "tool"}
    borrowed = offered - {
        p for p, owners in agent_loop.PROPERTY_OWNERS.items()
        if "test_precedence" in owners
    }
    assert not borrowed, (
        f"test_precedence is offered {sorted(borrowed)}, which belong to other "
        "tools; this is the property bag the measured runs filled from"
    )
    assert {"feature", "target"} <= set(branch.get("required") or ()), (
        "the two arguments all 37 measured calls omitted are still not required"
    )


def test_the_whole_enum_is_still_emittable():
    """The cost of establishing the invariant must not be reachability.

    The other way to close the enum/branch gap is to drop branchless tools from
    the enum. On an empty workspace `reachable_tools` returns five tools and
    none of them acquires anything, so that trade would cost a run its only
    routes in. This pins that it was not taken.
    """
    for scenario in (set(), _unreachable_scenario()):
        schema = compressed_action_schema(scenario)
        nameable = set()
        for branch in schema.get("anyOf") or [schema]:
            nameable |= set(branch["properties"]["tool"].get("enum") or [])
        assert nameable == set(TOOLS), (
            f"{sorted(set(TOOLS) - nameable)} can no longer be named"
        )


# ---------------------------------------------------------------- change 2


class _Loop:
    """`_reading_ledger` with its two collaborators stubbed, and nothing else.

    It reads exactly three things off `self`: the window (for the cap), the
    project id and the file size. Everything else in `AgentLoop.__init__` is
    irrelevant to the arithmetic under test and would make the failure it
    reports ambiguous.
    """

    def __init__(self, window: int, size: int):
        self._window = window
        self._size = size
        self.project_id = "p-harness-round2"

    _reading_ledger = AgentLoop._reading_ledger

    def _window_tokens(self) -> int:
        return self._window


@pytest.fixture()
def stub_size(monkeypatch):
    def apply(size: int):
        class _P:
            def stat(self):
                return type("S", (), {"st_size": size})()
        monkeypatch.setattr(
            agent_loop.wt, "resolve_in_project", lambda *a, **k: _P())
    return apply


def _read(offset: int, chars: int) -> Step:
    return Step(index=offset, thought="", tool="read_file",
                args={"path": "fees.json", "offset": offset},
                observation="x" * chars, ok=True, duration_sec=0.0)


def test_the_ledger_measures_the_page_the_model_was_handed(stub_size):
    """The 2768 artifact, replayed.

    Its `read_file` offsets are 0 / 28,604 / 57,208 -- exact multiples of the
    delivered page, because the cut marker names the continuing offset. Three
    reads, 85,812 contiguous characters.

    FAILS BEFORE: `read 0-6,000, 28,604-34,604, 57,208-63,208` and
    `UNREAD: 63,208-...`, which is three disjoint slices and a continuation
    pointer 22,604 bytes past the last byte the run actually holds.
    """
    # DERIVED, NOT PINNED. The artifact's offsets are 0 / 28,604 / 57,208
    # because that was `observation_cap` on a 131k window at the time it ran;
    # the shares have moved since and the number is 28,835 today. Pinning the
    # old literal would make this test assert the same stale constant the
    # ledger was asserting, which is the defect. What is invariant is that the
    # offsets are multiples of the cap, because the cut marker names the
    # continuing offset.
    cap = agent_loop.observation_cap(131_072)
    assert cap > agent_loop.MAX_OBSERVATION_CHARS, (
        "a window this large must scale the cap, or there is nothing to drift")
    total = 3 * cap
    stub_size(531_118)
    loop = _Loop(window=131_072, size=531_118)
    out = loop._reading_ledger(
        [_read(0, 40_000), _read(cap, 40_000), _read(2 * cap, cap)])
    assert f"read 0-{total:,}" in out, out
    assert f"{agent_loop.MAX_OBSERVATION_CHARS:,}" not in out, (
        "the ledger is still measuring pages with MAX_OBSERVATION_CHARS: " + out)
    assert f"UNREAD: {total:,}-531,118 (read_file offset={total})" in out, out


def test_an_interior_gap_is_reported_not_just_the_tail(stub_size):
    """FAILS BEFORE: UNREAD was computed from `merged[-1][1]`.

    A run that jumped forward and left a hole behind it was told the front of
    the file was covered, and handed a continuation offset pointing past the
    hole.
    """
    stub_size(100_000)
    loop = _Loop(window=131_072, size=100_000)
    out = loop._reading_ledger([_read(0, 10_000), _read(50_000, 10_000)])
    assert "10,000-50,000" in out, "the interior gap is invisible: " + out
    assert "(read_file offset=10000)" in out, (
        "the continuation offset skips the hole: " + out)


def test_a_fully_covered_file_still_says_so(stub_size):
    """The other side, so a detector that always reports a gap fails too."""
    stub_size(20_000)
    loop = _Loop(window=131_072, size=20_000)
    out = loop._reading_ledger([_read(0, 25_000)])
    assert "(whole file seen)" in out, out
    assert "UNREAD" not in out, out


def test_a_small_window_still_pages_at_the_floor(stub_size):
    """The cap is dynamic in BOTH directions.

    An unknown window returns `MAX_OBSERVATION_CHARS`, so a run on a model
    nothing is known about must still be told the truth about 6,000-char pages.
    This is what stops the fix being "replace one constant with a bigger one".
    """
    stub_size(20_000)
    loop = _Loop(window=0, size=20_000)
    out = loop._reading_ledger([_read(0, 25_000)])
    assert "read 0-6,000" in out, out
    assert "UNREAD: 6,000-20,000" in out, out
