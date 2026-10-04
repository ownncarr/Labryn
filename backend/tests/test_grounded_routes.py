"""A gate refusal must name the ROUTE, and the route must reach the judge.

MEASURED, DABstep dev 2697. 37 steps (the step budget extended it past 25), 33
of them `run_python`, a ledger holding two items and never once a fee figure.
`gateRefusals` = 1: the run tried a real answer, was refused, and then returned
"Not Applicable" to a question whose answer is "E:13.57". An INCORRECT
ABSTENTION — which costs the product its claim from the other side, because a
refusal machinery that declines ANSWERABLE questions is not honest, it is broken.

The refusal offered three exits. Two cost a sentence; the third said "run one of
<every grounding tool>", which is an INVENTORY, not a route. Abstention needs no
working out and an inventory does, so the gradient ran downhill. The fix is not
friction on the abstention exit — an abstention the harness argued the model out
of is a confident guess. It is that the refusal must say which claim was
unsupported, what evidence would support it, and which grounded route is
available for that KIND of quantity.

Which makes `_CLAIM_ROUTES` a claim about the ENGINE, and the reason this file
exists rather than a docstring: the FIRST version of that map shipped four of
eight entries naming a tool that provably could not flip its own judge, so the
advice sent the model back through the identical refusal — dev-2697 reproduced
by the text written to prevent it. Nothing in tests/ pinned route-to-judge
reachability (`grep -rn '_CLAIM_ROUTES|grounded_routes_for' tests/` returned
nothing), so all four were green. Part 2 below walks each surviving route from
its producer to its judge and asserts the verdict flips, each with a
non-vacuity twin.

Part 3 is the OTHER failure direction, and it is RED. Both producers added to
make the routes true certify evidence the engine never measured; both reproduce
against the live tools (scratchpad/probe_blockers.py, and inline here):

    test_precedence(order_by='merchant_id') on a 300-row CROSS-SECTIONAL frame
        -> ledger.time_points() == 300
        -> "Fee levels rose steadily over the period." GROUNDED
        (`dataset_nature.describe()` on that same file: is_temporal=False,
         order_for() -> None. There is no clock in it.)

    transform_data(ops=[filter merchant in [A,B], aggregate by merchant])
        on a frame whose true maximum is C
        -> "Merchant B has the highest fee of any merchant." GROUNDED

Neither was reachable before this change: `time_points` had one producer, the
`if order:` branch of `test_hypothesis`, where `order` comes from
`nature.order_for()` and is None unless the file is temporal; `ranking` had one
producer, `rank_signals`, whose candidate set the caller names explicitly. These
are the confident-guess regression, and they are reported rather than weakened.
"""
import numpy as np
import pandas as pd
import pytest

from app.engines.agent_loop import AgentLoop, _CLAIM_ROUTES, grounded_routes_for
from app.engines.antihallucination import (
    AntiHallucinationEngine, ClaimKind, Verdict,
)

PID = "proj-routes"


@pytest.fixture()
def loop(temp_workspace):
    (temp_workspace / PID).mkdir(parents=True, exist_ok=True)
    return AgentLoop(PID, save_pipeline=False)


def _write(root, frame: pd.DataFrame, name: str) -> str:
    frame.to_csv(root / PID / name, index=False)
    return name


ANSWER = "The mean fee is 13.57 and merchant C is the dearest of them all."


def _claim(text: str, kind, answer: str = ANSWER):
    """A claim shaped like the gate's own, for the refusal path only.

    `_gate_refusal` reads `.claim`, `.verdict.value` and `.reason`; the route
    lookup reads `.kind`. Part 2 uses REAL claims out of the engine instead —
    a shim cannot prove a judge flips.
    """
    start = answer.index(text)
    claim = type("C", (), {"text": text, "span": (start, start + len(text)), "kind": kind})()
    return type("V", (), {
        "claim": claim,
        "verdict": type("E", (), {"value": "ungrounded"})(),
        "reason": f"{text!r} is not supported",
    })()


def _verdict_for(sentence, ledger, kind):
    """The verdict the gate reaches for the claim of `kind` in `sentence`."""
    result = AntiHallucinationEngine.check(sentence, ledger)
    return next((v for v in result.verdicts if v.claim.kind is kind), None)


# ===========================================================================
# 1. The refusal carries a route for the KIND it refused
# ===========================================================================
def test_the_refusal_names_the_route_not_just_the_tool_inventory(loop):
    """dev-2697's exit 1 was a list of twelve names. It is now a route."""
    text = loop._gate_refusal([_claim("13.57", ClaimKind.NUMERIC)], ANSWER)

    assert "WHAT WOULD MAKE THIS CLAIM CITABLE IN THIS RUN" in text
    # The numeric route's substance, not merely its presence: the whole point is
    # that it names the tool AND how to use it for a figure.
    assert "transform_data" in text and "LABRYNN_RESULT" in text
    # And the exits all survive -- the abstention door stays open.
    assert "DELETE the claim" in text and "could not determine" in text


def test_the_route_is_specific_to_the_kind_refused(loop):
    """NON-VACUITY for the whole map. One blanket paragraph printed for every
    kind would satisfy the test above and change nothing about dev-2697."""
    numeric = loop._gate_refusal([_claim("13.57", ClaimKind.NUMERIC)], ANSWER)
    superlative = loop._gate_refusal([_claim("dearest", ClaimKind.SUPERLATIVE)], ANSWER)

    assert "A RANKING is grounded only over EVERY candidate" in superlative
    assert "A RANKING is grounded only over EVERY candidate" not in numeric
    # The numeric ROUTE, not the word "LABRYNN_RESULT" -- option 1's standing
    # boilerplate mentions the result block for every kind, so asserting on
    # that string would fail against a perfectly kind-specific message.
    assert "A FIGURE is grounded by the HARNESS computing it" not in superlative


def test_one_kind_gets_one_route_however_many_spans_failed(loop):
    """Eleven ungrounded figures are ONE route; printing it eleven times buries
    the span list that says WHERE."""
    text = loop._gate_refusal([_claim("13.57", ClaimKind.NUMERIC)] * 11, ANSWER)
    assert text.count("A FIGURE is grounded by the HARNESS computing it") == 1
    # The spans are still eleven -- the dedupe is on routes, not on claims.
    assert text.count(">>>13.57<<<") == 11


# ---------------------------------------------------------------------------
# The carve-out: a kind with no producer gets NO route, not the numeric one
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("kind", [ClaimKind.CAUSAL, ClaimKind.UNIVERSAL])
def test_a_kind_with_no_producer_in_this_harness_gets_no_route(kind):
    """Nothing here produces `design=interventional` or `full_population`, so
    any route line for these two could only repeat the judge's own rewrite or
    lie. Silently handing them the NUMERIC route is the failure mode this
    asserts against: it would send the model to measure a figure to fix a
    sentence whose defect is its verb."""
    assert kind not in _CLAIM_ROUTES
    assert grounded_routes_for([_claim("dearest", kind).claim]) == []


def test_the_refusal_does_not_point_at_a_route_that_is_not_there(loop):
    """"by the route above" with nothing above it is the incoherence the model
    reads, scrolls up, finds nothing, and then takes the exit needing no
    reading — dev-2697's gradient, restored by the fix for dev-2697."""
    causal = loop._gate_refusal([_claim("dearest", ClaimKind.CAUSAL)], ANSWER)
    assert "WHAT WOULD MAKE" not in causal
    assert "by the route above" not in causal
    assert "MEASURE what it rests on" in causal


def test_a_kind_with_a_route_does_point_at_it(loop):
    """NON-VACUITY twin of the test above: the wording must actually switch, or
    that assertion passes against a message that never says "route above" at
    all."""
    numeric = loop._gate_refusal([_claim("13.57", ClaimKind.NUMERIC)], ANSWER)
    assert "MEASURE it, by the route above" in numeric
    assert "MEASURE what it rests on" not in numeric


def test_a_claim_with_no_readable_kind_still_gets_a_route():
    """A refusal is the model's only way back from a blocked finish, so nothing
    in this path may raise or come back empty-handed on a malformed claim.
    Distinct from the carve-out above: absent `kind` degrades, a kind that is
    present and has no entry does not."""
    bare = type("C", (), {"text": "x"})()
    assert grounded_routes_for([bare]) == [_CLAIM_ROUTES[ClaimKind.NUMERIC]]


# ===========================================================================
# 2. REACHABILITY: each route's producer flips its own judge
# ===========================================================================
def test_the_temporal_route_reaches_the_temporal_judge(loop, temp_workspace):
    """The route sends a temporal claim to `test_precedence`. Until this change
    that tool recorded no `time_points` at all, so the run was refused, told to
    run it, ran it, and was refused identically."""
    frame = pd.DataFrame({
        "date": pd.date_range("2015-01-01", periods=120, freq="D"),
        "spend": np.linspace(1.0, 9.0, 120),
        "signups": np.linspace(2.0, 7.0, 120),
    })
    obs, ok, err = loop._execute("test_precedence", {
        "path": _write(temp_workspace, frame, "t.csv"),
        "feature": "spend", "target": "signups",
    }, 0)
    assert ok and err is None, obs[:300]

    assert loop.ledger.time_points() >= 2
    v = _verdict_for("Spend rose steadily across the period.", loop.ledger,
                     ClaimKind.TEMPORAL)
    assert v is not None and v.verdict is Verdict.GROUNDED, v and v.reason


def test_the_temporal_route_is_not_vacuous(loop):
    """NON-VACUITY. The same sentence against a run that measured nothing must
    still be refused, or the test above proves only that the judge is off."""
    v = _verdict_for("Spend rose steadily across the period.", loop.ledger,
                     ClaimKind.TEMPORAL)
    assert v is not None and v.verdict is Verdict.UNGROUNDED


def test_the_superlative_route_reaches_the_superlative_judge(loop, temp_workspace):
    """"which GROUP is highest" is the commonest question there is, and
    `rank_signals` — the only `ranking` producer — ranks FEATURES against a
    target, which is not that shape. So the applicable tool did not ground and
    the grounding tool did not apply."""
    frame = pd.DataFrame({
        "merchant": ["A", "B", "C", "D"] * 10,
        "fee": [10.0, 11.0, 90.0, 12.0] * 10,
    })
    obs, ok, err = loop._execute("transform_data", {
        "path": _write(temp_workspace, frame, "g.csv"),
        "ops": [{"op": "aggregate", "by": ["merchant"], "agg": {"fee": "mean"}}],
    }, 0)
    assert ok and err is None, obs[:300]

    v = _verdict_for("Merchant C has the highest fee.", loop.ledger,
                     ClaimKind.SUPERLATIVE)
    assert v is not None and v.verdict is Verdict.GROUNDED, v and v.reason


def test_a_snake_case_method_name_is_not_a_superlative(loop):
    """`newey_west` is an estimator name, not a claim that something is newest.

    The live harness run was blocked by a ranking gate because the generative
    `-est` matcher read a snake_case method identifier as English prose.
    """
    v = _verdict_for("I used newey_west standard errors.", loop.ledger,
                     ClaimKind.SUPERLATIVE)
    assert v is None


def test_a_whole_frame_aggregate_is_not_a_ranking(loop, temp_workspace):
    """NON-VACUITY. `by == []` is the ONE-figure-over-all-rows scalar, and one
    figure is not an order over candidates. If every aggregate stamped a
    ranking, the test above would pass against a stamp that means nothing."""
    frame = pd.DataFrame({
        "merchant": ["A", "B", "C", "D"] * 10,
        "fee": [10.0, 11.0, 90.0, 12.0] * 10,
    })
    obs, ok, err = loop._execute("transform_data", {
        "path": _write(temp_workspace, frame, "w.csv"),
        "ops": [{"op": "aggregate", "agg": {"fee": "mean"}}],
    }, 0)
    assert ok and err is None, obs[:300]

    assert not any(e.meta.get("ranking") for e in loop.ledger.items)
    v = _verdict_for("Merchant C has the highest fee.", loop.ledger,
                     ClaimKind.SUPERLATIVE)
    assert v is not None and v.verdict is Verdict.UNGROUNDED


# ===========================================================================
# 3. The OTHER failure direction: the producers certify what was not measured
# ===========================================================================
def test_precedence_does_not_certify_a_trend_on_a_file_with_no_clock(loop, temp_workspace):
    """`order_by` is MODEL-SUPPLIED, and the new stamp checks only that the name
    is a column — so any identifier with >= 2 distinct values now licenses every
    temporal claim in the answer.

    The tool's own auto-detect branch three lines above already refuses this
    file ("no column in x.csv orders these rows"); the caller-supplied path
    routes around that guard. The guard to reuse is the one `test_hypothesis`
    applies: stamp only when the run's `dataset_nature` verdict says there is a
    clock, which is also what makes the stamped number mean periods.
    """
    frame = pd.DataFrame({
        "merchant_id": [f"m{i}" for i in range(300)],
        "fee": np.linspace(0.0, 30.0, 300),
        "volume": np.linspace(5.0, 95.0, 300),
    })
    name = _write(temp_workspace, frame, "x.csv")

    from app.engines import dataset_nature as _dn
    from app.engines import workspace_tools as wt
    nature = _dn.describe(wt.resolve_in_project(PID, name))
    assert not nature.is_temporal and nature.order_for()[0] is None, (
        "fixture is wrong: this frame is supposed to have no time axis"
    )

    obs, ok, err = loop._execute("test_precedence", {
        "path": name, "feature": "fee", "target": "volume",
        "order_by": "merchant_id",
    }, 0)
    assert ok, obs[:300]

    v = _verdict_for("Fee levels rose steadily over the period.", loop.ledger,
                     ClaimKind.TEMPORAL)
    assert v is not None and v.verdict is Verdict.UNGROUNDED, (
        f"a trend was certified against an identifier column: {v.reason}"
    )


def test_a_ranking_over_a_filtered_subset_does_not_certify_a_superlative(
    loop, temp_workspace
):
    """The route text two hundred lines above the stamp says "A RANKING is
    grounded only over EVERY candidate, not the ones you happened to look at",
    and the judge's refusal says "only the tested candidate can be described,
    not its rank among untested ones". The stamp scans for the LAST aggregate
    and ignores every `filter` before it.

    The `rank_signals` defence does not transfer: there the caller names the
    candidates, so the scope is visible in the call. Here the filter is an op
    inside the very call that produces the stamp.
    """
    frame = pd.DataFrame({
        "merchant": ["A", "B", "C", "D"] * 10,
        "fee": [10.0, 11.0, 90.0, 12.0] * 10,   # C is the true maximum
    })
    obs, ok, err = loop._execute("transform_data", {
        "path": _write(temp_workspace, frame, "f.csv"),
        "ops": [
            {"op": "filter", "query": "merchant in ['A','B']"},
            {"op": "aggregate", "by": ["merchant"], "agg": {"fee": "mean"}},
        ],
    }, 0)
    assert ok and err is None, obs[:300]

    v = _verdict_for("Merchant B has the highest fee of any merchant.",
                     loop.ledger, ClaimKind.SUPERLATIVE)
    assert v is not None and v.verdict is Verdict.UNGROUNDED, (
        "a false superlative was certified over two of four candidates: "
        f"{v.reason}"
    )
