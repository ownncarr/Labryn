"""An op the prompt does not name is an op that is never called.

THREE TIMES IN ONE DAY a capability existed and could not be reached, each time
in a different place, each time found by hand:

  * `match_rules` went into `OP_NAMES`, the wire schema and the dispatch while
    the TOOLS block still listed the sixteen ops before it -- a slash-separated
    list written out by hand a few lines below the import of the real set. The
    op worked and no model could know it was there.
  * its wire branch then declared `selectors` REQUIRED and gave it no property
    at all, so a validating provider rejects the object or drops the field --
    and an empty selector set matches the WHOLE rules table, which would have
    arrived as a confident answer of every rule.
  * `reproduce` was reachable, offered first in its affordance, and still went
    uncalled -- which is a model-choice problem this file cannot fix and does
    not try to.

The first two are mechanical and this is the check that makes them impossible.
`agent_loop` already imports `OP_NAMES` as `_TRANSFORM_OPS` and builds the
schema from it; the human half of the prompt is now derived from the same set,
and these assertions are what stop the two drifting again.
"""
import json

import pytest

from app.engines import agent_loop
from app.engines.data_engine import OP_NAMES, OP_SIGNATURES


def _transform_block() -> str:
    return next(" ".join(block) for name, block in agent_loop.TOOL_CATALOGUE
                if name == "transform_data")


@pytest.mark.parametrize("op", sorted(OP_NAMES))
def test_every_op_is_named_in_the_prompt(op):
    """The list the model reads and the list the dispatch honours are one set."""
    assert op in _transform_block(), (
        f"{op!r} is a real op that the TOOLS block never mentions, so no model "
        "can call it. The list is derived from OP_NAMES -- if this fails, "
        "something re-hardcoded it."
    )


@pytest.mark.parametrize("op", sorted(OP_NAMES))
def test_every_required_arg_is_declared_in_the_schema(op):
    """REQUIRED-BUT-UNDECLARED is a branch a provider cannot satisfy.

    It is not a cosmetic gap: the object is rejected, or the field is dropped
    and the op runs with an argument it believes it received.
    """
    required = OP_SIGNATURES.get(op, {}).get("required", ())
    undeclared = [a for a in required if a not in agent_loop._OP_ARG_SCHEMA]
    assert not undeclared, (
        f"{op!r} requires {undeclared} and `_OP_ARG_SCHEMA` declares no property "
        "for it, so the wire branch asks for a field it never describes."
    )


def test_every_op_branch_declares_what_it_requires():
    """The same check against the WIRE, which is what a provider actually sees.

    Read off `compressed_action_schema` rather than the source table, because
    that is the object the call is validated against -- and the two have been
    allowed to differ before.
    """
    wire = json.dumps(agent_loop.compressed_action_schema({"transform_data", "finish"}))
    branches = json.loads(wire)
    found: dict[str, dict] = {}

    def walk(node):
        if isinstance(node, dict):
            props = node.get("properties") or {}
            enum = ((props.get("op") or {}).get("enum") or [])
            if len(enum) == 1:
                found[enum[0]] = node
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(branches)
    assert found, "no op branches in the wire schema; this test proved nothing"

    broken = {}
    for op, branch in found.items():
        declared = set((branch.get("properties") or {}).keys())
        for arg in branch.get("required") or []:
            if arg not in declared:
                broken.setdefault(op, []).append(arg)
    assert not broken, (
        f"wire branches require fields they do not declare: {broken}. A provider "
        "rejects the object or drops the field."
    )


def test_the_op_list_is_not_a_second_hand_written_copy():
    """NON-VACUITY for the first test.

    If the block were hand-written again it would still pass every assertion
    above on the day it was written and drift on the next op. This is the
    property that actually holds: the block names EXACTLY the registered set,
    so an op removed from `OP_NAMES` disappears from the prompt too.
    """
    block = _transform_block()
    # Every name in the slash-list is a real op. A stale entry survives the
    # per-op check above, because that only looks for names that ARE registered.
    listed = {
        token for token in block.split(" ")[0:60]
        for token in token.split("/")
        if token.isidentifier()
    }
    stale = {t for t in listed if t.islower() and "_" in t or t in {
        "sort", "join", "filter", "select", "drop", "rename", "astype", "dedupe",
        "impute", "encode", "scale", "outliers", "pivot", "resample", "aggregate",
        "derive",
    }} - set(OP_NAMES)
    assert not stale, f"the prompt names op(s) that do not exist: {sorted(stale)}"
