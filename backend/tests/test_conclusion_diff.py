"""A replay that carries the pipeline and drops the conclusion.

THE MEASURED FAILURE, twice, on two unrelated domains. A pipeline is promoted
from a run whose answer was a SUPERLATIVE. Next period's data goes through the
same pipeline: every step succeeds, every figure is right, the run reports
`complete` in 80ms with zero model calls -- and the thing the answer actually
said, *this group is the largest*, is now false about a different group. The
record has no field that could say so, and the user who asked for
re-runnability in the objective gets three numbers in last period's shape.

WHY THE DISTINCTION IS THE HARD PART. A figure that MOVED is not a conclusion
that INVERTED. Data changing between periods is the normal case; if the diff
shouted about it, the diff would be muted and then deleted. So these tests are
paired: **the same operation, in two domains sharing no vocabulary, must come
back `inverted` in one and `moved` in the other.** Passing one and failing the
other is how you tell the differ learned a domain instead of an operation.

Synthetic rows throughout, written by hand. No fixture, no benchmark, no
recorded output.
"""
import pytest

from app import store
from app.engines.pipeline_engine import PipelineEngine
from app.engines.replay import conclusion_diff, diff_findings, findings

pytestmark = pytest.mark.slow


# ======================================================================
# TWO DOMAINS, SHARING NO WORD, THROUGH THE WHOLE ENGINE
# ======================================================================
#: Domain A -- freight. The cheapest carrier becomes the dearest.
FREIGHT_BEFORE = [("northbridge", 900.0), ("silverline", 260.0), ("tollgate", 140.0)]
FREIGHT_AFTER = [("northbridge", 150.0), ("silverline", 275.0), ("tollgate", 910.0)]

#: Domain B -- schooling. Every score moves, hard, and the ranking is untouched.
SCORES_BEFORE = [("willow", 88.0), ("juniper", 71.0), ("cedar", 54.0)]
SCORES_AFTER = [("willow", 61.0), ("juniper", 49.0), ("cedar", 37.0)]


@pytest.fixture()
def project(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("projconcl", name="conclusions")
    (temp_workspace / "projconcl" / "data").mkdir(parents=True, exist_ok=True)
    return "projconcl"


def _csv(temp_workspace, rel, header, rows):
    path = temp_workspace / "projconcl" / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        ",".join(header) + "\n" + "".join(f"{a},{b}\n" for a, b in rows), encoding="utf-8")
    return str(path).replace("\\", "/")


def _two_runs(temp_workspace, project, name, header, before, after):
    """Promote a group-and-total pipeline, then run it on each period."""
    label, measure = header
    first = _csv(temp_workspace, f"data/{name}_before.csv", header, before)
    second = _csv(temp_workspace, f"data/{name}_after.csv", header, after)
    steps = [{
        "tool": "transform_data", "ok": True,
        "thought": f"total {measure} per {label}",
        "args": {"path": first,
                 "ops": [{"op": "aggregate", "by": [label], "agg": {measure: "sum"}}]},
    }]
    pid = PipelineEngine.from_agent_steps(project, name, steps, dataset_path=first)
    return PipelineEngine.run(pid, dataset_path=first), PipelineEngine.run(
        pid, dataset_path=second)


def test_domain_a_freight_the_conclusion_inverts_and_the_run_says_so(
        temp_workspace, project):
    """The dearest carrier changes. That is the finding, and it must be named."""
    _, second = _two_runs(temp_workspace, project, "freight",
                          ("carrier", "freight_cost_usd"), FREIGHT_BEFORE, FREIGHT_AFTER)
    concl = second["conclusion"]

    assert concl["verdict"] == "inverted"
    flipped = {f["fact"]: (f["before"], f["after"]) for f in concl["inverted"]}
    assert flipped["max:freight_cost_usd"] == ("northbridge", "tollgate")
    assert flipped["min:freight_cost_usd"] == ("tollgate", "northbridge")
    # The sentence a human reads has to contain the reversal, not a verdict word.
    assert "THE CONCLUSION CHANGED" in concl["note"]
    assert "northbridge" in concl["note"] and "tollgate" in concl["note"]
    # And the stage it happened at, because "something changed" is not actionable.
    assert concl["answerStep"]["capability"] == "data_transform"
    assert [s["verdict"] for s in concl["stages"]] == ["inverted"]


def test_domain_b_scores_every_figure_moves_and_the_conclusion_holds(
        temp_workspace, project):
    """Same operation, other nouns, and the honest answer is the quiet one.

    Every classroom's mean falls by a lot. Nothing about the finding changed.
    A differ that calls this an inversion is a differ nobody leaves switched on.
    """
    _, second = _two_runs(temp_workspace, project, "scores",
                          ("classroom", "mean_score"), SCORES_BEFORE, SCORES_AFTER)
    concl = second["conclusion"]

    assert concl["verdict"] == "moved"
    assert concl["inverted"] == []
    assert {f["fact"] for f in concl["moved"]} == {
        "mean_score@willow", "mean_score@juniper", "mean_score@cedar"}
    assert "conclusion held" in concl["note"]


def test_a_first_run_says_it_cannot_know_rather_than_that_nothing_changed(
        temp_workspace, project):
    """`unknown` is the third answer, and a first run is the plainest case of it."""
    first, _ = _two_runs(temp_workspace, project, "freight",
                         ("carrier", "freight_cost_usd"), FREIGHT_BEFORE, FREIGHT_AFTER)
    assert first["conclusion"]["verdict"] == "unknown"
    assert "nothing to compare" in first["conclusion"]["note"]


def test_identical_data_through_the_engine_is_unchanged_not_moved(
        temp_workspace, project):
    _, second = _two_runs(temp_workspace, project, "freight",
                          ("carrier", "freight_cost_usd"), FREIGHT_BEFORE, FREIGHT_BEFORE)
    assert second["conclusion"]["verdict"] == "unchanged"


# ======================================================================
# THE FALSE-ALARM CLASS, which is what kills a diff in production
# ======================================================================
def test_paths_hashes_and_timestamps_are_never_a_conclusion():
    """Every real replay changes these. If they were ordinal, everything inverts.

    This is the refusal that keeps the feature installed: a guard that fires on
    every run is switched off by the first person it wakes up.
    """
    rows = [{"region": "arbor", "spend": 10.0}, {"region": "quay", "spend": 4.0}]
    before = findings({"result": rows, "outputPath": "/ws/a/out__1.csv",
                       "sourceSha256": "aa" * 16, "startedAt": "2026-01-01T00:00:00Z",
                       "durationSec": 0.31})
    after = findings({"result": rows, "outputPath": "/ws/a/out__2.csv",
                      "sourceSha256": "bb" * 16, "startedAt": "2026-04-01T00:00:00Z",
                      "durationSec": 9.87})
    d = diff_findings(before, after)
    assert d["verdict"] == "unchanged", d
    assert d["inverted"] == []
    assert d["moved"] == []


def test_a_group_appearing_is_not_a_reordering_of_the_groups_that_were_there():
    """Next period's export has a new row. The ranking of the old rows is intact.

    Restricting the order comparison to the shared labels is the difference
    between reporting a real inversion and reporting every growing dataset.
    """
    before = findings({"result": [{"depot": "kiln", "units": 9.0},
                                  {"depot": "marsh", "units": 3.0}]})
    after = findings({"result": [{"depot": "kiln", "units": 11.0},
                                 {"depot": "penrose", "units": 5.0},
                                 {"depot": "marsh", "units": 4.0}]})
    d = diff_findings(before, after)
    assert d["verdict"] == "moved", d
    assert d["inverted"] == []
    # And the new group is not silently swallowed.
    assert any("penrose" in u for u in d["unknown"])


def test_a_tie_at_the_top_is_reported_as_a_tie_and_not_as_a_winner():
    """Two labels at the max is not one label at the max.

    Picking the first row would make the conclusion a function of the row order,
    so re-sorting the input would invert it.
    """
    f = findings({"result": [{"ward": "belfry", "cases": 7.0},
                             {"ward": "ansell", "cases": 7.0},
                             {"ward": "corry", "cases": 2.0}]})
    assert f["max:cases"] == "ansell|belfry"
    # And breaking the tie IS a conclusion change.
    later = findings({"result": [{"ward": "belfry", "cases": 8.0},
                                 {"ward": "ansell", "cases": 7.0},
                                 {"ward": "corry", "cases": 2.0}]})
    assert diff_findings(f, later)["verdict"] == "inverted"


# ======================================================================
# WHAT IT REFUSES TO GUESS
# ======================================================================
def test_an_output_with_nothing_ordinal_returns_unknown_not_unchanged():
    """A lone scalar with no peer has no ranking, and a bare number that moved
    cannot say whether a finding held. `unknown`, with the numbers still shown."""
    before = {"rowCount": 400.0}
    after = {"rowCount": 512.0}
    d = diff_findings(before, after)
    assert d["verdict"] == "unknown"
    assert d["moved"][0]["delta"] == 112.0


def test_an_envelope_of_counters_is_not_evidence_that_the_conclusion_held():
    """The near-miss. Every capability envelope carries counters, and every
    counter's sign is `+` forever.

    Counting an unchanged sign as ordinal evidence turns a step that states no
    conclusion into a confident *"the figures moved and the conclusion held"* —
    precisely the false reassurance this whole object exists to remove. A sign
    still raises an inversion when it FLIPS; it never carries the claim that
    there was something to hold.
    """
    before = findings({"rowsIn": 400, "rowsOut": 400, "columnsIn": 6,
                       "outputPath": "/ws/p/step__1.csv", "persisted": True,
                       "durationSec": 0.4})
    after = findings({"rowsIn": 512, "rowsOut": 512, "columnsIn": 6,
                      "outputPath": "/ws/p/step__2.csv", "persisted": True,
                      "durationSec": 1.9})
    assert before == {} and after == {}
    d = diff_findings(before, after)
    assert d["verdict"] == "unknown", d
    assert d["ordinalFactsCompared"] == 0


def test_an_unchanged_sign_alone_does_not_certify_that_a_finding_held():
    """The second half of the same near-miss, for a REAL measurement.

    `p` going 0.03 -> 0.07 with the sign unchanged is not evidence the
    conclusion survived: the threshold that would decide it is in the question,
    and the question is not in the pipeline. A sign still raises an inversion
    when it flips. It never certifies.
    """
    before = findings({"stdout": '<<<LABRYNN_RESULT>>>{"p": 0.03}<<<END>>>'})
    after = findings({"stdout": '<<<LABRYNN_RESULT>>>{"p": 0.07}<<<END>>>'})
    assert before["sign:p"] == after["sign:p"] == "+"
    d = diff_findings(before, after)
    assert d["verdict"] == "unknown", d
    assert d["moved"][0]["fact"] == "p"


def test_a_scalar_crossing_zero_inverts_even_with_no_table():
    """A direction is a conclusion. `-0.4` to `+0.3` is not the same finding."""
    before = findings({"stdout": '<<<LABRYNN_RESULT>>>{"association": -0.41}<<<END>>>'})
    after = findings({"stdout": '<<<LABRYNN_RESULT>>>{"association": 0.28}<<<END>>>'})
    assert before["sign:association"] == "-"
    d = diff_findings(before, after)
    assert d["verdict"] == "inverted"
    assert d["inverted"] == [{"fact": "sign:association", "before": "-", "after": "+"}]


def test_a_boolean_flipping_is_an_inversion():
    before = findings({"stdout": '<<<LABRYNN_RESULT>>>{"threshold_met": true}<<<END>>>'})
    after = findings({"stdout": '<<<LABRYNN_RESULT>>>{"threshold_met": false}<<<END>>>'})
    assert diff_findings(before, after)["verdict"] == "inverted"


def test_two_runs_that_share_no_step_cannot_be_compared():
    d = conclusion_diff({"runId": "plrun-old", "results": []},
                        {"runId": "plrun-new", "results": []})
    assert d["verdict"] == "unknown"
    assert "no step of either run stated a comparable fact" in d["note"]


def test_a_wide_table_keeps_its_argmax_when_it_loses_its_rows():
    """Beyond the label ceiling the ranking is dropped and the extremes are not.

    A 400-row aggregate must not degrade to `unknown`: the superlative is
    exactly the fact that still fits.
    """
    rows = [{"sku": f"s{i:03d}", "held": float(i)} for i in range(60)]
    f = findings({"result": rows})
    assert f["max:held"] == "s059"
    assert "order:held" not in f
    assert not any(k.startswith("held@") for k in f)
