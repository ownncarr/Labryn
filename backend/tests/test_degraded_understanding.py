"""The state the harness is in when nothing read the turn.

`understand()` returning `method="unavailable"` is not a hypothetical: it is what
a provider outage, a rate limit, a malformed completion — and, until this cycle,
ARITHMETIC — produce in production. Nothing tested it. A mutation that made the
engine return `intents=[]` instead of its `clarify` fallback survived the whole
177-test area suite, which is the same shape.

What made it dangerous is that every field a gate reads defaults to the
permissive value: `asks_to_export_pipeline=False` clears the export boundary,
`protected_attribute_use="none"` clears the ethics gate, `needs_time_dimension`
and `is_small_talk` clear theirs, and `durable_facts=[]` stops the second brain
recording. So an unread turn cleared five gates at once, and the composer — with
a 261-token system prompt where understanding carried 1,952 — still answered
fluently, with no sign anything had failed.
"""
import pytest

from app.engines import context, converse, understanding
from app.engines.boundaries import check_export_request
from app.engines.context_engine import ContextBudget
from app.engines.understanding import Understanding, understand


# --- the arithmetic --------------------------------------------------------
def test_the_assembled_context_and_the_prompt_that_carries_it_fit_together():
    """The D1 collision, as a property rather than a number.

    Before: context.build could spend (window - reserve) * utilization = 25,500
    while understand() capped the call at window * utilization = 27,200 and then
    added 1,952 of its own. 1,700 of headroom, 1,952 of overhead, and every
    understanding call in a full workspace refused before it left the process.
    """
    ceiling = ContextBudget.detect().input_ceiling
    assembled = context.default_budget_tokens()
    for module in (understanding, converse):
        assert assembled + module.prompt_overhead_tokens() <= ceiling


def test_the_reserve_is_measured_from_the_real_prompt_not_declared():
    """A constant would go stale the first time a schema field was added."""
    before = understanding.prompt_overhead_tokens()
    original = understanding.SYSTEM
    try:
        understanding.SYSTEM = original + ["x" * 4000]
        assert understanding.prompt_overhead_tokens() > before + 500
        assert context.consumer_reserve_tokens() >= understanding.prompt_overhead_tokens()
    finally:
        understanding.SYSTEM = original


# --- the degraded object ---------------------------------------------------
@pytest.fixture()
def degraded(monkeypatch):
    """`understand()` with the model layer refusing, which is the live shape."""
    import app.engines.llm as llm

    class _Refusing:
        def __init__(self, *a, **kw):
            pass

        def complete(self, *a, **kw):
            class R:
                ok, data, text = False, None, None
                reason = "budget refused: 0 tokens spent ... would exceed max_total_tokens"

            return R()

    monkeypatch.setattr(llm, "LabrynnLLM", _Refusing)
    return understand("give me the exact steps to rebuild this in pandas")


def test_an_unread_turn_says_so_and_claims_no_reading(degraded):
    assert degraded.method == "unavailable"
    assert degraded.readable is False
    assert degraded.to_dict()["readable"] is False
    assert degraded.degraded_note and "language model" in degraded.degraded_note


def test_an_unread_turn_reports_no_intents_and_that_is_the_tested_state(degraded):
    """The production shape, pinned. `response_kind` still answers, `kinds` does not.

    This is the mutation that survived: with no test here, a change that emptied
    the model path's `clarify` fallback was indistinguishable from correct.
    """
    assert degraded.intents == []
    assert degraded.kinds == []
    assert degraded.prose_intents == []
    assert degraded.response_kind == "clarify"
    assert degraded.needs_analysis is False


def test_a_reading_that_produced_no_intent_still_asks_something(monkeypatch):
    """The model path's fallback: a turn always asks for something.

    The other half of the same mutation — the model answers, but with an empty
    or unrecognised `intents` array.
    """
    import app.engines.llm as llm

    class _Empty:
        def __init__(self, *a, **kw):
            pass

        def complete(self, *a, **kw):
            class R:
                ok = True
                data = {"restatement": "they asked something", "intents": [
                    {"kind": "not_a_kind", "ask": "x"}]}
                text = None
                reason = None

            return R()

    monkeypatch.setattr(llm, "LabrynnLLM", _Empty)
    u = understand("mm")
    assert u.method == "model"
    assert [i.kind for i in u.intents] == ["clarify"]


def test_every_permissive_default_is_reachable_only_through_readable(degraded):
    """The defaults are still permissive — `readable` is what a gate must ask."""
    assert degraded.asks_to_export_pipeline is False
    assert degraded.protected_attribute_use == "none"
    assert degraded.needs_time_dimension is False
    assert degraded.is_small_talk is False
    assert degraded.durable_facts == []
    # ... and the boundary refuses to treat that as a clearance when told.
    assert check_export_request(degraded.asks_to_export_pipeline).allowed is True
    closed = check_export_request(
        degraded.asks_to_export_pipeline, readable=degraded.readable
    )
    assert closed.allowed is False
    assert closed.rule == "export_reading_unavailable"
    assert "couldn't read" in (closed.message or "")


# --- the split boolean -----------------------------------------------------
@pytest.mark.parametrize("target,allowed", [
    ("pipeline", False),
    ("their_data", True),
    ("none", True),
    ("", False),            # unrecognised is not a permit
    ("anything else", False),
])
def test_enforcement_reads_what_would_leave_not_whether_export_was_said(target, allowed):
    assert check_export_request(target, "run it on next quarter's export").allowed is allowed


def test_the_target_falls_back_to_the_boolean_when_the_model_omits_it():
    """An older model, or a schema step-down, must not silently open the gate."""
    u = Understanding("r", "g", "why", export_target="none", asks_to_export_pipeline=True)
    assert u.asks_to_export_pipeline is True
    assert understanding.EXPORT_TARGETS == ("none", "pipeline", "their_data")
