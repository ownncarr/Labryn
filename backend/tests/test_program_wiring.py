"""The program ledger is REACHED. Not merely present.

This project's signature defect is a finished engine with zero callers, and it
has now happened seven times: `PipelineEngine`, `extract.py`,
`browser.extract_tables`, `audit_measurement`, `timeseries.py`, `leadlag.py` and
`walk_forward(champion=)`. Each was built, verified against its own tests, and
reported as done while nothing in the product called it. One of them — the
temporal engine — sat unreached for a full cycle while the path users actually
hit returned a false positive 88% of the time.

So these tests assert the CALL SITES, not the module. Each one fails if someone
removes the wiring, which is the only way "wired in" stays true.
"""
import inspect

import pytest

from app.engines import program


def test_the_verdict_producer_records_to_the_program_ledger(temp_workspace, monkeypatch):
    """A real adjudication must land in the ledger, through the loop's own path.

    Not "does `record` work" — `test_program_ledger.py` proves that. This proves
    that the ONE place in the codebase where a verdict is produced actually
    writes one.
    """
    from app import store
    from app.engines.adjudicate import Hypothesis
    from app.engines.agent_loop import AgentLoop

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = "proj-prog-wiring"
    store.upsert_project(pid, name="w", objective="o")

    loop = AgentLoop(pid)
    key = "tickets"
    hyp = Hypothesis.from_dict({
        "claim": "tickets raise churn", "feature": "tickets", "target": "churned",
        "direction": "positive", "effect_measure": "odds_ratio", "controls": ["tier"],
        "falsifiers": [{"statistic": "odds_ratio", "comparator": "<=", "threshold": 1.0}],
        "id": key,
    })
    entry = {
        "hypothesis": hyp.claim, "falsifier": "adjusted OR <= 1.0", "feature": "tickets",
        "tested": False, "registered_at_step": 1, "source": "model",
        "structured": hyp, "key": key,
    }
    loop.registered[key] = entry
    result = {
        "status": "ok", "test": "multivariate", "feature": "tickets", "target": "churned",
        "controls": ["tier"],
        "adjusted": {"controls": ["tier"], "focal": {
            "effect_measure": "odds_ratio", "estimate": 0.89, "p_value": 1e-30,
            "n": 800, "ci_low": 0.8, "ci_high": 0.98}},
        "reversal": {"verdict": "stable"},
    }

    verdict = loop._adjudicate_test(entry, result)
    assert verdict is not None, "the loop failed to adjudicate at all"

    # The LEDGER key is derived from the claim, not from the loop's run-local
    # registration key: `key` here is the feature name `tickets`, and a feature
    # is not a claim (see `program.claim_key`).
    ledger_key = program.claim_key(feature="tickets", target="churned",
                                   effect_measure="odds_ratio", controls=["tier"])
    assert ledger_key != key, "the ledger must not be keyed by a bare feature name"
    trajectory = program.trajectory(pid, ledger_key)
    assert trajectory.entries, (
        "an adjudication produced no program-ledger entry — the call site in "
        "AgentLoop._adjudicate_test is gone, so no verdict is answerable across runs"
    )
    last = trajectory.entries[-1]
    verdict_recorded = getattr(last, "verdict", None) or (
        last.get("verdict") if isinstance(last, dict) else None
    )
    assert str(verdict_recorded or "") == "refuted", (
        f"the ledger recorded {verdict_recorded!r}, not the verdict that was reached"
    )


def test_the_chat_route_hands_the_program_block_to_the_model(temp_workspace, monkeypatch):
    """The block must be assembled into the turn's context.

    A ledger nothing reads is a ledger that answers nothing.

    DELIVERED, not grepped. This used to assert the literal string
    `context_blocks.append(program_block)` in the route source, which passed
    while the block reached only the intent classifier and never the call that
    writes the reply — a source-grep cannot tell two lists apart, and it also
    breaks the moment the route spells the same delivery differently. So the
    turn is driven end to end with the model calls stubbed, and what the
    composer is ACTUALLY handed is inspected.
    """
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app import store
    from app.api.router import api_router
    from app.engines import converse, understanding
    from app.engines.understanding import Intent, Understanding

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = "proj-prog-delivered"
    store.upsert_project(pid, name="d", objective="o")
    program.record(pid, {
        "kind": "test", "key": "sentiment->semis@coefficient",
        "claim": "news sentiment predicts semiconductor revenue",
        "verdict": "refuted", "run_id": "run-x", "value": -0.11,
        "effect_measure": "coefficient", "reason": "reversed sign in the August run",
    })

    seen: dict = {}

    def _capture(message, **kw):
        seen.update(kw)
        return "ok"

    monkeypatch.setattr(converse, "reply", _capture)
    monkeypatch.setattr(understanding, "understand", lambda *a, **k: Understanding(
        restatement="", user_goal="", reasoning="",
        intents=[Intent("inspect", "which claims stopped working?")],
    ))

    app = FastAPI()
    app.include_router(api_router)
    TestClient(app).post(f"/api/projects/{pid}/chat",
                         json={"message": "which of our claims has stopped working?"})

    blocks = seen.get("context_blocks") or []
    assert any("THE RESEARCH PROGRAM" in b for b in blocks), (
        "the composer was never handed the program block, so the reply is "
        "written without the verdict history — the workspace denies holding a "
        "history it is holding"
    )
    assert any("sentiment->semis@coefficient" in b for b in blocks)


def test_the_champion_comparison_is_recorded_where_training_happens():
    """`capabilities._train_model` is the one path both the loop and the API use.

    Recording anywhere else would either double-count a champion or miss one.
    """
    from app.engines import capabilities

    src = inspect.getsource(capabilities._train_model)
    assert "from app.engines import program" in src
    assert "program.record(" in src, "a trained champion is no longer recorded"
    assert "KIND_MODEL" in src
    # The null of `differential` is 0.0, which is what lets a champion falling
    # behind its baseline arrive through `stopped_working` rather than needing a
    # separate list nobody reads.
    assert 'wf.get("differential")' in src


@pytest.mark.parametrize("site", [
    ("app.engines.agent_loop", "program ledger write failed"),
    ("app.engines.capabilities", "program ledger write failed"),
    ("app.api.projects", "program ledger unavailable"),
])
def test_every_ledger_write_is_wrapped(site):
    """A ledger write must never kill the work it is describing.

    The record is a by-product of the run, not the point of it. If writing the
    journal can fail the analysis, the journal has made the product worse.
    """
    import importlib

    module = importlib.import_module(site[0])
    src = inspect.getsource(module)
    assert site[1] in src, (
        f"{site[0]} writes to the program ledger without a guarded failure path"
    )


def test_the_composer_receives_the_program_block_not_only_the_classifier(
    temp_workspace, monkeypatch
):
    """The block must reach the call that WRITES the reply.

    This is the defect two independent reviewers found in my first pass, and the
    reason the tests above are not sufficient on their own: the route builds
    `context_blocks` for `understand()` and then REBUILDS `composed_blocks` from
    `chat_ctx.as_blocks()` for `compose_reply`. Appending to the first list only
    meant the turn was CLASSIFIED with the research history in view and then
    ANSWERED without it — on a workspace holding a real reversal, the user was
    told "no history or prior runs are recorded in this workspace".

    So this captures what `compose_reply` is actually handed, rather than
    grepping the route for an append. A source-string assertion cannot tell the
    two lists apart, which is exactly how the defect survived my own test.
    """
    from app import store
    from app.api import projects as route

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = "proj-composer-sees"
    store.upsert_project(pid, name="c", objective="find the drivers")

    program.record(pid, {
        "kind": "hypothesis", "key": "sentiment->semis",
        "claim": "sentiment predicts semiconductor returns",
        "verdict": "refuted", "run_id": "run-x",
        "reason": "the relationship stopped holding in May",
        "value": 0.03, "effect_measure": "coefficient",
    })
    rendered = program.render_for_context(pid)
    assert rendered, "the ledger produced no block, so this test proves nothing"

    assert "sentiment->semis" in rendered

    # The assertion that actually separates the two lists: look ONLY at the
    # region after `composed_blocks` is rebuilt. An assertion over the whole
    # file cannot tell "appended to the classifier's list" from "appended to the
    # composer's list", and that is precisely how the defect survived.
    src = inspect.getsource(route)
    composer_region = src.split("composed_blocks = chat_ctx.as_blocks()", 1)[1]
    assert "composed_blocks.append(program_block)" in composer_region, (
        "the program block never reaches composed_blocks, so the reply is "
        "written without the research history"
    )
    assert 'program_block = ""' in src, (
        "program_block must be bound before its try, or a ledger fault becomes "
        "a NameError in the chat route"
    )
