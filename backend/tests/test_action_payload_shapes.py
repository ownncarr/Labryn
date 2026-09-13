"""A halt must always say why, and a wrapped action is still an action.

MEASURED, alpha task 05A. The server log read:

    [INFO] labrynn.agent_loop: Agent loop halted:

— with nothing after the colon. `_next_action` halts when the payload is not a
dict, and that check also catches the SUCCESS path (`ok` true, payload some
other shape), where `res.reason` is empty by construction. So `classify_stop`
saw no reason, defaulted to `model_unavailable`, and the run was reported to the
user as a provider outage that had not happened.

The other half: the action schema is an `anyOf` of per-tool objects, and
providers sometimes satisfy that with `[{...}]`. This codebase has already seen
it as `$: expected type ['object'], got list`. The model chose a tool and filled
its arguments; an array around it is a serialisation quirk, and discarding the
run for it throws away a correct decision.
"""
import pytest

from app.engines.agent_loop import AgentLoop


class _Returns:
    """An LLM layer that hands back exactly one prepared result."""

    def __init__(self, **kw):
        from app.engines.llm import CompletionResult

        self.result = CompletionResult(**kw)

    def complete(self, *a, **k):
        return self.result


def _ask(loop):
    return loop._next_action("why do customers churn", None, [])


@pytest.fixture()
def loop(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    return AgentLoop("proj-shapes")


ACTION = {"thought": "profile it first", "tool": "profile_dataset", "path": "data/x.csv"}


# ----------------------------------------------------------------------
def test_a_single_element_array_is_unwrapped_not_discarded(loop):
    loop.llm = _Returns(ok=True, source="model", data=[ACTION])
    assert _ask(loop) == ACTION


def test_a_plain_object_is_untouched(loop):
    loop.llm = _Returns(ok=True, source="model", data=ACTION)
    assert _ask(loop) == ACTION


def test_two_actions_in_one_response_are_refused(loop):
    """One action per turn is the loop's contract. Silently taking the first
    would hide a model emitting more than it is allowed to."""
    loop.llm = _Returns(ok=True, source="model", data=[ACTION, ACTION])
    assert _ask(loop) is None
    assert "2 items" in loop._last_reason


def test_an_empty_array_is_refused_with_a_reason(loop):
    loop.llm = _Returns(ok=True, source="model", data=[])
    assert _ask(loop) is None
    assert loop._last_reason


# ----------------------------------------------------------------------
# THE HALT ALWAYS SAYS WHY
# ----------------------------------------------------------------------
@pytest.mark.parametrize("payload", [[], [1, 2], "a string", 42, None, [ACTION, ACTION]])
def test_no_halt_is_ever_silent(loop, payload):
    """An empty reason becomes `model_unavailable` downstream, which tells the
    user their provider is down when it is not."""
    loop.llm = _Returns(ok=True, source="model", data=payload)
    assert _ask(loop) is None
    assert loop._last_reason, f"halted silently on {type(payload).__name__}"
    assert loop._last_reason.strip() != ""


def test_the_reason_names_the_shape_that_arrived(loop):
    loop.llm = _Returns(ok=True, source="model", data="not an object")
    _ask(loop)
    assert "str" in loop._last_reason


def test_a_real_failure_keeps_its_own_reason(loop):
    """The layer's reason wins where it has one -- the synthesised message is a
    fallback for the path that has none, not a replacement."""
    loop.llm = _Returns(ok=False, source="unavailable", reason="circuit breaker open")
    assert _ask(loop) is None
    assert loop._last_reason == "circuit breaker open"


def test_the_unwrap_is_not_vacuous(loop):
    """NON-VACUITY. If the unwrap accepted anything, the two-item and empty
    cases above would pass against a loop that cannot tell them apart."""
    loop.llm = _Returns(ok=True, source="model", data=[["nested"]])
    assert _ask(loop) is None


# ----------------------------------------------------------------------
# A REFUSAL MUST SAY WHAT IS CALLABLE
# ----------------------------------------------------------------------
def _execute(loop, action):
    return loop._execute(str(action.get("tool") or ""), action, 1)


def test_a_missing_tool_is_not_reported_as_an_unknown_one(loop):
    """`Unknown tool ''` tells the model nothing it can act on. `tool` is
    required on every branch of the schema, so an empty one means the schema
    was bypassed and the action never named a move at all."""
    msg, ok, err = _execute(loop, {"thought": "x"})
    assert ok is False and err == "InvalidArguments"
    assert "No tool was named" in msg
    assert "Unknown tool" not in msg


def test_an_unknown_tool_is_told_what_it_could_have_called(loop):
    msg, ok, _err = _execute(loop, {"tool": "nonsense"})
    assert ok is False
    assert "Unknown tool 'nonsense'" in msg
    assert "finish" in msg, "a refusal that does not say what IS callable is a dead end"


def test_both_refusals_name_only_reachable_tools(loop):
    """Offering a tool this workspace cannot use sends the model into a second
    refusal — the shape house rule 6 exists to stop."""
    msg, _ok, _err = _execute(loop, {"tool": "nonsense"})
    # No dataset on this loop, so the dataset-only tools must not be offered.
    assert "train_model" not in msg
    assert "test_hypothesis" not in msg
