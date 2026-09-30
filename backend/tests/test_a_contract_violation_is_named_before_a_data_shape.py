"""Testing a different outcome than you registered is refused, and said first.

ATTRIBUTED, NOT GUESSED. `test_agent_loop_wiring.py::
test_a_registered_target_mismatch_is_refused_before_testing` is green at
`8e9cd4e` and red at `0d6a76e`, confirmed in a detached worktree with no other
change in the tree.

IT WAS NOT RE-ORDERED. THE GUARD WAS BLINDED. The preflight still sits above
the fit, exactly where it was. `0d6a76e` added a `target` filter to
`_lookup_registration`, which is right for the verdict path that asks "which
registration is this test adjudicating" and wrong for the ONE caller whose job
is to catch a test whose target CONTRADICTS the registration: a lookup filtered
by target can only ever hand it a registration whose target already matches.
Measured at `2ff5512`, with `tickets -> churn_binary` on the record and
`tickets -> churn` tested:

    _lookup_registration("tickets", target="churn")  -> None
    _registered_test_mismatch(None, ...)             -> ""      (no refusal)
    the fit then ran and failed on collinear controls -> ExecutionFailed

So a run with two problems heard about one. It would have fixed the controls
and gone on testing the wrong outcome -- which is the exact failure the finish
gate already names.

THE TWO DOMAINS share no vocabulary and neither appears in `ledgers/` or
`backend/tests/` (checked with `grep -riw`).
"""

from __future__ import annotations

import pytest

from app.engines.agent_loop import AgentLoop


# ------------------------------------------------------------ the two domains
#: GRAIN STORAGE. `granary_loss_flag` is the registered outcome; `thresher_hours`
#: is a second, legitimate column that is NOT what was registered.
GRAIN_STORAGE = {
    "feature": "granary_moisture_pct",
    "registered_target": "granary_loss_flag",
    "other_target": "thresher_hours",
    "objective": "why does stored grain spoil",
}

#: LOBSTER FISHERY. Same shape, no shared word.
LOBSTER_FISHERY = {
    "feature": "creel_immersion_hours",
    "registered_target": "berried",
    "other_target": "lobster_landed_kg",
    "objective": "what drives the size of a haul",
}

DOMAINS = {"grain_storage": GRAIN_STORAGE, "lobster_fishery": LOBSTER_FISHERY}


def _dataset(project_id: str, domain: dict) -> str:
    import numpy as np
    import pandas as pd

    from app.engines import workspace_tools as wt

    rng = np.random.default_rng(11)
    n = 200
    feature = rng.normal(10, 2, n)
    pd.DataFrame({
        domain["feature"]: feature,
        domain["registered_target"]: (feature > 10).astype(int),
        domain["other_target"]: 0.4 * feature + rng.normal(0, 1, n),
    }).to_csv(wt.project_root(project_id) / "d.csv", index=False)
    return "d.csv"


def _register(loop, domain, *, target, controls, step_index=0, effect_measure=None):
    action = {
        "hypothesis": f"{domain['feature']} moves {target}",
        "falsifier": {"statistic": "odds_ratio", "comparator": "<=", "threshold": 1},
        "feature": domain["feature"],
        "target": target,
        "controls": controls,
    }
    if effect_measure:
        action["effect_measure"] = effect_measure
    return loop._execute("record_hypothesis", action, step_index=step_index)


# ---------------------------------------------------- the contract comes first
@pytest.mark.parametrize("name", sorted(DOMAINS))
def test_a_registered_target_mismatch_is_refused_before_the_data_shape(
    name, temp_workspace
):
    """TWO problems in one call: the wrong outcome AND a collinear control.

    The contract violation is the one that must be reported, because the model
    can only fix what it is told about -- and a run that fixes the controls and
    re-runs is still measuring an outcome it never registered.
    """
    domain = DOMAINS[name]
    loop = AgentLoop("proj-contract")
    path = _dataset("proj-contract", domain)

    _register(loop, domain, target=domain["registered_target"],
              controls=[domain["feature"]], effect_measure="odds_ratio")

    out, ok, err = loop._execute("test_hypothesis", {
        "path": path,
        "feature": domain["feature"],
        "target": domain["other_target"],
        # The SECOND problem, deliberately left in: the feature is also a
        # control, so the adjusted fit cannot be built either.
        "controls": [domain["feature"]],
    }, step_index=1)

    assert not ok and err == "InvalidArguments"
    assert f"registered target {domain['registered_target']!r}" in out
    assert loop.tests_run == [], "the wrong test must not enter multiplicity"


@pytest.mark.parametrize("name", sorted(DOMAINS))
def test_the_mismatch_is_named_rather_than_the_fit_failure(name, temp_workspace):
    """The refusal a model reads must be the contract one, not the fit one.

    This is the distinction the regression erased: both calls were refused, so
    `ok` never moved. What moved was WHICH sentence the model was handed.
    """
    domain = DOMAINS[name]
    loop = AgentLoop("proj-which")
    path = _dataset("proj-which", domain)

    _register(loop, domain, target=domain["registered_target"],
              controls=[domain["feature"]], effect_measure="odds_ratio")
    out, _ok, _err = loop._execute("test_hypothesis", {
        "path": path, "feature": domain["feature"],
        "target": domain["other_target"], "controls": [domain["feature"]],
    }, step_index=1)

    assert "pre-registered hypothesis" in out
    assert "both the feature and a control" not in out, (
        "the data-shape complaint arrived instead of the contract violation"
    )


# ----------------------------------- and the exact match still wins, as built
@pytest.mark.parametrize("name", sorted(DOMAINS))
def test_an_exact_target_match_still_wins_over_the_fallback(name, temp_workspace):
    """`0d6a76e` built the target filter so one feature could carry TWO
    registrations. The repair must not take that away: the fallback is ORDERED,
    so an exact target match is still preferred and neither registered test is
    refused as a mismatch."""
    domain = DOMAINS[name]
    loop = AgentLoop("proj-both")
    path = _dataset("proj-both", domain)

    _register(loop, domain, target=domain["registered_target"], controls=[],
              step_index=0)
    _register(loop, domain, target=domain["other_target"], controls=[],
              step_index=1)

    for step, target in ((2, domain["registered_target"]),
                         (3, domain["other_target"])):
        out, ok, err = loop._execute("test_hypothesis", {
            "path": path, "feature": domain["feature"], "target": target,
        }, step_index=step)
        assert ok, f"a registered test of {target!r} was refused: {err} {out[:200]}"
        assert "pre-registered hypothesis" not in out
