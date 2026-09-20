"""What the engine measured must reach the reader that judges it.

Two defects of one shape, both in `agent_loop`, both "a fact was computed
correctly and died before the reader saw it":

  * `test_hypothesis` has FOUR exits and only THREE filed the columns the test
    held together, so the DEFAULT exit -- the plain bivariate test -- recorded
    a `statistical_test` with no meta at all. `_judge_relational` reads
    `meta['measured_columns']` and therefore reported "no test in this run
    measured two or more columns together" about the test the same run had
    just run.
  * `_run_terms` kept only `str`/`int`/`float` argument values, so a column
    named inside a list or a dict read as a column the run never touched, and
    `objective.check` accused correct runs of ignoring their own filter.

GATE 2 -- two domains sharing no vocabulary, so a pass on one and a failure on
the other would mean the code learned a domain rather than an operation:

    A COCHINEAL DYEWORKS        cochineal, nopal, carmine, mordant, dye_lot,
                                alum_ratio, vat_id, shade_delta
    A PNEUMATIC TUBE DISPATCH   canister, tube_run, dispatch_psi, blower,
                                carrier_id, transit_s, station

Checked before use: `cochineal`, `nopal`, `carmine`, `mordant`, `dyeworks`,
`canister`, `pneumatic` and `blower` had zero occurrences anywhere in
`ledgers/`, `app/` or `tests/`.

EVERY BEHAVIOURAL ASSERTION IS PARAMETRISED OVER BOTH WORLDS, and the
refusal cases are here too: a relaxation that no longer refuses anything has
not been improved, it has been removed.
"""
import json

import pytest

from app.engines import agent_loop as al

DYEWORKS = {
    "id": "dyeworks",
    "group": "mordant",           # the categorical feature
    "value": "shade_delta",       # the numeric target
    "third": "alum_ratio",        # a column NO test holds with the other two
    "levels": ("alum", "chrome"),
    "file": "vat_log.csv",
}
TUBES = {
    "id": "tubedispatch",
    "group": "blower",
    "value": "transit_s",
    "third": "dispatch_psi",
    "levels": ("low", "high"),
    "file": "carrier_log.csv",
}
WORLDS = [DYEWORKS, TUBES]
IDS = [w["id"] for w in WORLDS]


# ======================================================================
# 1. A STRUCTURED ARGUMENT IS SOMETHING THE RUN TOUCHED
# ======================================================================
class _Step:
    def __init__(self, tool, args):
        self.tool, self.args = tool, args


class _NoVocabulary:
    """`known_columns` empty on purpose: this isolates the ARGUMENT source.

    `_run_terms` has three sources and the ledger's column vocabulary would
    supply these names by another route, which would make the test pass on a
    tree where the argument half is still broken.
    """

    def known_columns(self):
        return set()


class _Loop:
    ledger = _NoVocabulary()


@pytest.mark.parametrize("world", WORLDS, ids=IDS)
def test_a_column_named_inside_a_structured_argument_was_touched(world):
    """The defect, at the width the harness actually records it.

    `transform_data` puts the grouped column, the filtered field AND the
    aggregation inside `ops`, two levels down a list of dicts. Before this
    change every one of them was dropped between the run and the checker.
    """
    steps = [_Step("transform_data", {
        "path": f"data/{world['file']}",
        "ops": [
            {"op": "filter", "query": f"{world['group']} == '{world['levels'][0]}'"},
            {"op": "aggregate", "agg": [{"column": world["value"], "value": "mean"}]},
        ],
        "output_path": f"data/{world['id']}_rollup.csv",
    })]
    terms = al.AgentLoop._run_terms(_Loop(), steps)

    assert world["group"] in " ".join(terms), "the filtered column was dropped"
    assert world["value"] in terms, "the aggregated column was dropped"
    assert "mean" in terms, "the aggregation the run applied was dropped"
    # Each scalar is its OWN term. `objective._covered` is a substring test, so
    # one joined string would let a short field name match across the seam
    # between two column names.
    assert world["value"] in terms and terms.count(world["value"]) >= 1


@pytest.mark.parametrize("world", WORLDS, ids=IDS)
def test_the_scalar_arguments_are_untouched(world):
    """This round WIDENS what is kept and moves nothing that was already kept."""
    steps = [_Step("profile_dataset", {"path": f"data/{world['file']}", "limit": 5})]
    terms = al.AgentLoop._run_terms(_Loop(), steps)
    assert terms == ["profile_dataset", f"data/{world['file']}", "5"]


@pytest.mark.parametrize("world", WORLDS, ids=IDS)
def test_a_top_level_argument_NAME_is_still_not_a_term(world):
    """The wire schema's own words never enter -- only the run's.

    `_argument_terms` is called per argument VALUE, so `path` and `ops` are not
    terms. A key INSIDE a value is the run's word and is one: `{"vat_id":
    "sum"}` names the column in the key.
    """
    steps = [_Step("transform_data", {"ops": [{world["third"]: "sum"}]})]
    terms = al.AgentLoop._run_terms(_Loop(), steps)
    assert world["third"] in terms, "a column named as a nested KEY was dropped"
    assert "ops" not in terms, "the argument's own schema name became a term"
    assert "path" not in terms


def test_it_still_refuses_to_stringify_what_it_cannot_read():
    """The refusal half. An object is not a term, and depth is bounded.

    Widening the filter to `str(value)` on anything would put `<object at
    0x...>` in the haystack, where `objective._covered`'s substring rule can
    match a field name out of a memory address.

    IMPORTED HERE AND NOT AT MODULE SCOPE, so that on a tree without the
    flattener this ONE test errors and the other fourteen still run and fail
    on BEHAVIOUR. A module that cannot be collected proves only that a name is
    missing.
    """
    from app.engines.agent_loop import _argument_terms

    assert _argument_terms(object()) == []
    assert _argument_terms(None) == []
    assert _argument_terms({"a": object()}) == ["a"]

    deep = nested = {}
    for level in range(12):
        nested["down"] = {"leaf": f"level{level}"}
        nested = nested["down"]
    flat = _argument_terms(deep)
    assert "level0" in flat, "the shallow levels must still be read"
    assert "level9" not in flat, "an unbounded walk is not a fix, it is a hazard"


# ======================================================================
# 2. A TEST THE RUN RAN IS A TEST THE JUDGE CAN SEE
# ======================================================================
def _project(world, temp_workspace, monkeypatch):
    """One CSV with a real group difference, and a loop pointed at it."""
    import numpy as np
    import pandas as pd

    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()

    pid = f"proj-{world['id']}"
    data = temp_workspace / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(11)
    lo, hi = world["levels"]
    pd.DataFrame({
        world["group"]: [lo] * 60 + [hi] * 60,
        world["value"]: list(rng.normal(40, 2, 60)) + list(rng.normal(48, 2, 60)),
        world["third"]: list(rng.normal(1, 0.2, 120)),
    }).to_csv(data / world["file"], index=False)

    loop = al.AgentLoop(pid, run_id=f"run-{world['id']}", model="scripted",
                        dataset_path=f"data/{world['file']}", save_pipeline=False)
    return loop, pid


@pytest.mark.parametrize("world", WORLDS, ids=IDS)
def test_a_bivariate_test_files_the_columns_it_held_together(world, temp_workspace,
                                                             monkeypatch):
    """The plain bivariate exit -- the default, and the one that filed nothing.

    Driven through `_dispatch` so the assertion is about the branch the run
    takes, not about a dict assembled here.
    """
    loop, _pid = _project(world, temp_workspace, monkeypatch)
    observation, ok, error = loop._dispatch(
        "test_hypothesis",
        {"tool": "test_hypothesis", "path": f"data/{world['file']}",
         "feature": world["group"], "target": world["value"]},
        step_index=3,
    )
    assert ok, f"{error}: {observation[:200]}"
    # This is the bivariate branch and not one of the three that already filed.
    assert observation.startswith("TEST: anova "), observation.splitlines()[0]

    filed = [e for e in loop.ledger._items
             if (e.meta or {}).get("measured_columns")]
    assert filed, "the test ran and the ledger recorded no measured columns"
    held = {c.lower() for e in filed for c in e.meta["measured_columns"]}
    assert {world["group"], world["value"]} <= held
    assert loop.ledger.measured_column_sets() == [{world["group"], world["value"]}]


@pytest.mark.parametrize("world", WORLDS, ids=IDS)
def test_the_judge_grounds_the_sentence_the_test_supports(world, temp_workspace,
                                                          monkeypatch):
    """End to end: the gate, not just the meta key.

    A test that stopped at `measured_columns` would pass on a ledger the judge
    still could not read -- which is the defect one layer down.
    """
    from app.engines.antihallucination import AntiHallucinationEngine

    loop, _pid = _project(world, temp_workspace, monkeypatch)
    loop._dispatch("profile_dataset",
                   {"tool": "profile_dataset", "path": f"data/{world['file']}"},
                   step_index=0)
    loop._dispatch("test_hypothesis",
                   {"tool": "test_hypothesis", "path": f"data/{world['file']}",
                    "feature": world["group"], "target": world["value"]},
                   step_index=1)

    said = (f"The {world['group']} level is associated with {world['value']} "
            f"across the rows measured here.")
    verdicts = [v for v in AntiHallucinationEngine.check(said, loop.ledger).verdicts
                if v.claim.kind.value == "relational"]
    assert verdicts, "no relational claim was extracted, so this proves nothing"
    assert all(v.verdict.value == "grounded" for v in verdicts), [
        (v.verdict.value, v.reason) for v in verdicts]
    assert all(not v.unresolved for v in verdicts)


@pytest.mark.parametrize("world", WORLDS, ids=IDS)
def test_a_third_column_the_test_never_held_is_still_refused(world, temp_workspace,
                                                             monkeypatch):
    """THE REFUSAL. Filing two columns must not license a claim about three.

    A test over (group, value) does not support a sentence that also names a
    third column -- and a fix that made every relational sentence ground would
    have removed the check rather than repaired it.
    """
    from app.engines.antihallucination import AntiHallucinationEngine

    loop, _pid = _project(world, temp_workspace, monkeypatch)
    loop._dispatch("profile_dataset",
                   {"tool": "profile_dataset", "path": f"data/{world['file']}"},
                   step_index=0)
    loop._dispatch("test_hypothesis",
                   {"tool": "test_hypothesis", "path": f"data/{world['file']}",
                    "feature": world["group"], "target": world["value"]},
                   step_index=1)

    overreach = (f"The {world['group']} level is associated with {world['value']} "
                 f"at every level of {world['third']}.")
    verdicts = [v for v in AntiHallucinationEngine.check(overreach, loop.ledger).verdicts
                if v.claim.kind.value == "relational"]
    assert verdicts
    assert any(v.verdict.value != "grounded" for v in verdicts), (
        "a test over two columns licensed a sentence about three")
    assert any(world["third"] in (v.reason or "") for v in verdicts), [
        v.reason for v in verdicts]


@pytest.mark.parametrize("world", WORLDS, ids=IDS)
def test_a_leakage_screen_is_still_not_a_joint_measurement(world, temp_workspace,
                                                           monkeypatch):
    """THE SECOND REFUSAL, and it is a decision rather than an oversight.

    `screen_leakage` is a STATISTICAL_TEST that holds `(candidate, target)`
    pairs one at a time and never holds the candidates together. Filing its
    columns as one measured set would license a joint claim over columns no
    test ever held jointly -- a false GROUNDING, which is worse than the
    unresolved verdict it would replace.
    """
    loop, _pid = _project(world, temp_workspace, monkeypatch)
    observation, ok, _err = loop._dispatch(
        "screen_leakage",
        {"tool": "screen_leakage", "path": f"data/{world['file']}",
         "target": world["value"]},
        step_index=0,
    )
    assert ok, observation[:200]
    assert loop.ledger.measured_column_sets() == [], (
        "a leakage screen was recorded as a test that held columns together")
