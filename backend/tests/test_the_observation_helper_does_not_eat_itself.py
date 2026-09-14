"""`_obs` must terminate, and must not be its own fallback.

WHAT HAPPENED. `_obs` was introduced to route every tool observation through
one encoder, replacing 24 hand-written `json.dumps(x, indent=2, default=str)`
call sites. The replacement was done with a regex over the file -- and the
pattern matched the fallback inside `_obs`'s OWN body, rewriting

    return compact.encode_if_smaller(obj, json_text=json.dumps(obj, indent=2, default=str))

into

    return compact.encode_if_smaller(obj, json_text=_obs(obj))

so the helper called itself forever. Every observation in every run became
"RecursionError: maximum recursion depth exceeded". A DABstep task that had
previously used 6 steps spent all 18 of its steps on it and returned nothing.

THE GENERAL SHAPE, which is why this file exists rather than a one-line fix: a
mechanical rewrite applied to the file that DEFINES the helper will eat the
definition, because the definition is the clearest example of the pattern being
replaced. The fallback in a wrapper is always the expression that wrapper
replaces, so it always matches.

Both tests below would have failed on the broken build -- the first by raising,
the second by reading the source.
"""
import ast
import inspect
import textwrap
import json

import pytest

from app.engines import agent_loop


def test_obs_terminates_on_a_nested_object():
    """The direct check: it returns, on the shape a real tool emits."""
    payload = {
        "result": [{"a": 1, "b": 2}, {"a": 3, "b": 4}],
        "meta": {"nested": {"deeper": {"deepest": [1, 2, 3]}}},
        "outputPath": "data/out.csv",
    }
    out = agent_loop._obs(payload)
    assert isinstance(out, str) and out
    # Nothing is silently dropped on the way through.
    assert "result" in out and "outputPath" in out


def test_obs_does_not_call_itself():
    """The structural check, which is what stops the regex coming back.

    `test_obs_terminates_on_a_nested_object` catches TODAY's bug; this catches
    the next mechanical edit, including one that recurses only on an input this
    file does not happen to test.
    """
    # Parsed, not grepped. The body carries a comment explaining this very bug,
    # and a text search would match the explanation and fail on a correct file
    # -- a test that cannot tell code from prose about the code is a test that
    # gets deleted the first time it cries wolf.
    tree = ast.parse(textwrap.dedent(inspect.getsource(agent_loop._obs)))
    calls = [n.func.id for n in ast.walk(tree)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
    assert "_obs" not in calls, (
        "`_obs` calls itself. Its fallback must be the literal `json.dumps(...)` "
        "it replaces -- a self-reference there is infinite recursion on every "
        "observation in the product."
    )


def test_obs_never_returns_more_than_the_json_it_replaces():
    """The property the 24 call sites were converted on the strength of."""
    for payload in [
        {"a": 1},
        {"rows": [{"x": i, "y": i * 2} for i in range(30)]},
        {"deep": {"a": {"b": {"c": {"d": 1}}}}},
        {"empty": [], "none": None, "zero": 0},
    ]:
        raw = json.dumps(payload, indent=2, default=str)
        assert len(agent_loop._obs(payload)) <= len(raw)


@pytest.mark.parametrize("payload", [
    {"k": 0}, {"k": ""}, {"k": False}, {"k": None}, {"k": []},
])
def test_falsy_observations_still_produce_text(payload):
    """A measured zero must not encode to nothing -- see the encoder's own
    tests; repeated here because `_obs` is the path that actually ships."""
    assert agent_loop._obs(payload).strip()
