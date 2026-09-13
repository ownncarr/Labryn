"""Every block this round built must actually reach the model.

WHY THIS FILE EXISTS, stated plainly: twelve mechanisms in this codebase have
been complete, tested, correct — and never called. `recall` was the twelfth. An
entire retrieval index with 17 passing tests, over a store holding 2,081
messages and 32 findings, that no run had ever read back.

The pattern is not carelessness about wiring. It is that building a mechanism
and proving it works FEELS like finishing, and the wiring is one line that no
test covers, because the mechanism's own tests pass without it.

So these tests assert the CALLER, never the callee. Each one runs the real
`_next_action` against a real workspace and looks for the block in the prompt
that was actually sent. Deleting a `volatile.append(...)` line in `_next_action`
fails here even though every test of the module behind it still passes.
"""
import pytest

from app import store
from app.engines import provenance
from app.engines.agent_loop import AgentLoop
from app.engines.context_usage import (
    CAT_RECALL, CAT_STATE, CAT_SYSTEM, CAT_TOOLS,
)


@pytest.fixture()
def wired(tmp_path, monkeypatch):
    """A workspace with something of every kind in it, and a captured prompt."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    monkeypatch.setattr(store, "_INITIALISED", False, raising=False)
    store.init_db()

    pid = "proj-wired"
    # PROFILED BY THE REAL PROFILER, not a hand-written dict.
    #
    # The first version of this fixture invented the keys (`path`,
    # `targetGuess`) and so did the code under test, so both halves agreed
    # about a shape production never produces — and `workspace_state` shipped
    # unable to name a target or tell two files apart. Going through the real
    # capability is what stops that happening again here.
    import pandas as pd

    from app.engines.capabilities import CapabilityRegistry, register_builtins

    (tmp_path / pid / "data").mkdir(parents=True, exist_ok=True)
    csv = tmp_path / pid / "data" / "churn.csv"
    pd.DataFrame({
        "tenure": range(9054),
        "tickets": [i % 7 for i in range(9054)],
        "churned": [i % 2 for i in range(9054)],
    }).to_csv(csv, index=False)
    store.upsert_project(pid, name="wired", dataset_profile=register_builtins(
        CapabilityRegistry()).invoke("dataset_profile", file_path=str(csv)))
    store.create_run("run-wired", pid, "why do customers churn")
    store.save_hypotheses("run-wired", pid, [
        {"id": "h-dead", "statement": "tenure is associated with churned",
         "status": "refuted",
         "reason": "the association vanished once plan was held fixed"},
    ])
    store.save_models("run-wired", pid, [provenance.stamp(
        {"id": "m-asked", "targetColumn": "churned", "featuresUsed": ["tickets"],
         "scoreable": False, "notScoreableReason": "no artifact"},
        step=4, run_id="run-wired", tool="train_model",
        decision=type("D", (), {"granted": True, "ask": "build me a churn model",
                                "state": "granted"})(),
    )])

    captured = {}

    class _Capture:
        def complete(self, plan, schema=None, budget=None, **kw):
            captured["plan"] = plan
            raise RuntimeError("stop; the prompt is what is under test")

    loop = AgentLoop(pid, run_id="run-wired", dataset_path="data/churn.csv")
    loop.llm = _Capture()
    with pytest.raises(RuntimeError):
        loop._next_action("why do customers churn", "data/churn.csv", [])
    captured["loop"] = loop
    return captured


def _labelled(plan, label: str) -> str:
    return "\n".join(t for _z, l, t in plan.parts() if l == label)


# ----------------------------------------------------------------------
def test_the_workspace_state_block_reaches_the_prompt(wired):
    """The block that replaced `WORKSPACE: file (341,522 bytes)`."""
    block = _labelled(wired["plan"], CAT_STATE)
    assert "WHAT THIS WORKSPACE HOLDS" in block, "the state block is not being sent"
    assert "9,054 rows" in block, "the measured shape did not reach the model"


def test_a_refuted_hypothesis_reaches_the_prompt(wired):
    """Only UNTESTED pre-registrations used to be rendered, so a claim the run
    had already killed was invisible and cost a step to re-test."""
    block = _labelled(wired["plan"], CAT_STATE)
    assert "RULED OUT" in block
    assert "vanished once plan was held fixed" in block, "the reason is the whole value"


def test_provenance_reaches_the_prompt(wired):
    """The consent gate's answer used to be computed and thrown away."""
    assert "you asked for this at step 4" in _labelled(wired["plan"], CAT_STATE)


def test_what_recall_returns_reaches_the_prompt(wired, monkeypatch):
    """`recall` was built, tested, and called by nothing — the twelfth such
    mechanism. This fails if the block is removed from `_next_action`, which no
    test in `test_recall.py` can do.

    ASSERTED ON THE PROMPT, not on the call. The first version of this test
    spied on `recall()` and asserted it had been invoked — and mutation testing
    showed that deleting the `volatile.append(Section(CAT_RECALL, ...))` line
    left it PASSING, because recall was still called and its answer was simply
    thrown away. A guard on "we asked" cannot see "we ignored the answer", and
    ignoring the answer is precisely the defect this file is about.

    The recalled text is substituted so the assertion does not depend on what
    the index happens to hold: a workspace with nothing relevant correctly
    recalls nothing, and a guard that needs a hit would pass or fail on fixture
    content rather than on the wiring.
    """
    import app.engines.agent_loop as AL

    marker = "RECALL-MARKER: something this workspace established earlier"
    monkeypatch.setattr(
        AL._recall, "recall",
        lambda *a, **k: type("R", (), {"render": lambda self: marker})(),
    )

    captured = {}

    class _Capture:
        def complete(self, plan, **kw):
            captured["plan"] = plan
            raise RuntimeError("stop")

    loop = AgentLoop("proj-wired", run_id="run-wired", dataset_path="data/churn.csv")
    loop.llm = _Capture()
    with pytest.raises(RuntimeError):
        loop._next_action("why do customers churn", "data/churn.csv", [])

    assert marker in _labelled(captured["plan"], CAT_RECALL), (
        "recall ran and its answer never reached the model"
    )


def test_the_context_panel_is_measured_on_the_prompt_that_was_sent(wired):
    """The panel must describe THIS call, not a previous one or an average."""
    usage = wired["loop"].context_usage
    assert usage is not None, "no context panel was produced for the call"
    assert usage.category(CAT_SYSTEM).tokens > 0
    assert usage.category(CAT_TOOLS).tokens > 0
    assert usage.category(CAT_STATE).tokens > 0
    # The two clocks stay two clocks.
    assert usage.window > 0 and usage.used_tokens > 0
    assert usage.spend is not None


def test_every_block_sent_carries_a_budget_category(wired):
    """An unlabelled kilobyte in the window is a block nobody has decided the
    cost of. This is the drift guard for the panel as a whole."""
    unlabelled = [
        t[:80] for _z, label, t in wired["plan"].parts() if label == "unlabelled"
    ]
    assert not unlabelled, f"un-categorised prompt blocks: {unlabelled}"


def test_the_guards_here_are_not_vacuous(wired):
    """NON-VACUITY. If `parts()` returned nothing, every assertion above that
    looks for a string would fail — but the panel test and this one would not,
    so prove the prompt is real."""
    parts = wired["plan"].parts()
    assert len(parts) > 5
    assert any(z == "stable" for z, _l, _t in parts)
    assert any(z == "volatile" for z, _l, _t in parts)
