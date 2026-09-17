"""Relationship-map tests.

The load-bearing property, and the reason this module exists: a pair that moves
together ONLY because a third column moves both must be reported as VANISHING
under conditioning, not as a finding. That is the entry a correlation matrix
gets wrong, so it is the sharpest test here.

The second load-bearing property: no arrow is ever drawn from an association.
Direction comes from a clock or from a person, and from nothing else.

Every test is written so it fails when the guard it names is removed, not merely
when the code crashes. Each was mutation-checked -- see the module note at the
bottom for what was broken and what failed.
"""
import inspect
import json
import re

import numpy as np
import pandas as pd
import pytest

from app.engines import multivariate, relationships
from app.engines.dataset_nature import TEMPORAL
from app.engines.pipeline_graph import PREDICTIVE_VERDICTS, UNTESTED, VERDICTS, Relationship
from app.engines.relationships import map_relationships
from tests.conftest import code_text


@pytest.fixture(scope="module")
def confounded() -> pd.DataFrame:
    """C moves BOTH a and b, and a and b touch nothing of each other.

    corr(a, b) is around 0.6 -- comfortably "strong" to layer 1 -- and is
    entirely manufactured by c. A correlation matrix reports this pair; the
    conditioning layer must not.
    """
    rng = np.random.default_rng(11)
    n = 600
    c = rng.normal(0, 1, n)
    return pd.DataFrame({
        "c_driver": c,
        "a_effect": c + rng.normal(0, 1, n),
        "b_effect": 2.0 * c + rng.normal(0, 1, n),
    })


@pytest.fixture(scope="module")
def direct() -> pd.DataFrame:
    """x and y are genuinely tied, and w is associated with both without
    accounting for either -- so there IS something to condition on and the
    association still has to survive it."""
    rng = np.random.default_rng(3)
    n = 600
    x = rng.normal(0, 1, n)
    return pd.DataFrame({
        "x_cause": x,
        "y_outcome": 1.5 * x + rng.normal(0, 1, n),
        "w_sibling": 0.5 * x + rng.normal(0, 1, n),
    })


@pytest.fixture(scope="module")
def independent() -> pd.DataFrame:
    """Five columns that have nothing to do with one another."""
    rng = np.random.default_rng(19)
    return pd.DataFrame({f"col_{i}": rng.normal(0, 1, 500) for i in range(5)})


@pytest.fixture(scope="module")
def ordered_file(tmp_path_factory) -> str:
    """A file with a CLOCK, on which 'lead' demonstrably precedes 'follow'.

    Contemporaneous AND lagged: layer 1 is a contemporaneous screen, so a pair
    with NO same-row association never reaches layer 3 at all (see the module
    docstring's ceiling note). The lag is what the direction layer must find.

    One fixture, not a copy per test: three tests need this exact frame, and
    three hand-written copies of a seeded generator is how two of them quietly
    stop testing the same thing.
    """
    rng = np.random.default_rng(5)
    n = 400
    lead = rng.normal(0, 1, n)
    follow = 0.5 * lead + np.r_[0.0, 0.9 * lead[:-1]] + rng.normal(0, 0.3, n)
    path = tmp_path_factory.mktemp("ordered") / "ordered.csv"
    pd.DataFrame({
        "day": pd.date_range("2024-01-01", periods=n, freq="D").astype(str),
        "lead": lead,
        "follow": follow,
    }).to_csv(path, index=False)
    return str(path)


def _edge(result, a, b):
    for edge in result["map"]:
        if {edge["a"], edge["b"]} == {a, b}:
            return edge
    return None


# ----------------------------------------------------------------------
# THE ONE A CORRELATION MATRIX GETS WRONG
# ----------------------------------------------------------------------
def test_an_association_that_exists_only_through_a_confounder_vanishes(confounded):
    result = map_relationships(confounded)
    edge = _edge(result, "a_effect", "b_effect")
    assert edge is not None, "layer 1 must still see the (spurious) association"
    assert edge["strength"] >= 0.4
    assert edge["survives"] is False, edge["conditioning_detail"]
    assert "c_driver" in edge["conditioned_on"]
    assert "VANISHES" in edge["conditioning_detail"]
    # And it must be the headline, not a field three keys down.
    assert "VANISH" in result["summary"].upper()


def test_a_genuinely_direct_pair_survives_conditioning(direct):
    result = map_relationships(direct)
    edge = _edge(result, "x_cause", "y_outcome")
    assert edge is not None
    assert edge["conditioned_on"], "there was a column associated with both; it must be used"
    assert edge["survives"] is True, edge["conditioning_detail"]
    assert "SURVIVES" in edge["conditioning_detail"]


def test_survives_is_three_state_not_a_boolean(direct):
    """An unconditioned pair and a surviving pair must not look alike."""
    result = map_relationships(direct, max_conditioned=0)
    edge = _edge(result, "x_cause", "y_outcome")
    assert edge["survives"] is None
    assert edge["conditioned_on"] == []
    assert "NOT CONDITIONED" in edge["conditioning_detail"]


# ----------------------------------------------------------------------
# DIRECTION COMES FROM A CLOCK OR A PERSON. NEVER FROM STRENGTH.
# ----------------------------------------------------------------------
def test_no_edge_from_an_unordered_file_carries_a_direction(confounded, direct):
    for frame in (confounded, direct):
        result = map_relationships(frame)
        assert result["map"], "fixture must produce edges for this test to mean anything"
        for edge in result["map"]:
            assert edge["direction"] is None, edge
            assert edge["direction_source"] is None, edge
            assert "NO DIRECTION" in edge["direction_detail"]


def test_direction_source_is_only_ever_time_or_user(ordered_file, confounded, direct):
    """The whole point: however strong an association is, it draws no arrow."""
    seen = set()
    for source in (confounded, direct, ordered_file):
        edges = map_relationships(source)["map"]
        assert edges, f"{source} must produce edges for this test to mean anything"
        for edge in edges:
            seen.add(edge["direction_source"])
    assert seen <= {None, "time", "user"}, seen


def test_a_clock_is_what_licenses_an_arrow(ordered_file):
    result = map_relationships(ordered_file)
    assert result["direction_basis"]["ordering"] == TEMPORAL
    edge = _edge(result, "lead", "follow")
    assert edge is not None
    # leadlag is deliberately strict -- the nested F and the asymmetry of the
    # cross-correlation profile must agree -- and this fixture is built to
    # satisfy both, so the arrow is expected. It must be sourced to the clock and
    # worded as precedence, never as cause.
    assert edge["relationship"]["verdict"] in VERDICTS
    assert edge["direction"] == "lead precedes follow"
    assert edge["direction_source"] == "time"
    assert "ON ORDERED ROWS" in edge["direction_detail"]
    # The caveat on a timed edge must say what precedence is NOT.
    assert "not cause" in edge["not_causal_reason"]


def test_a_user_claim_is_carried_as_a_claim_and_never_as_a_verdict(confounded):
    result = map_relationships(
        confounded,
        claims=[{"source": "a_effect", "target": "b_effect", "claim": "drives"}],
    )
    edge = _edge(result, "a_effect", "b_effect")
    assert edge["relationship"]["claim"] == "drives"
    # Nothing measured a direction on an unordered file, so the verdict is the
    # deny-by-default one -- the claim did not become one.
    assert edge["relationship"]["verdict"] == UNTESTED
    assert edge["relationship"]["evidence"] is None
    assert edge["direction_source"] == "user"
    assert "asserted by the user" in edge["direction"]


def test_a_user_claim_cannot_reverse_a_measured_direction(ordered_file):
    """The user owns the ARROW they drew; the harness owns the verdict on it.

    The clock measures 'lead precedes follow'. A user who writes the pair the
    other way round must get their own orientation back with the verdict read
    onto it -- `follow reflects lead` -- and NOT the measured `predicts` moved
    across onto the reversed arrow, which would emit "follow predicts lead"
    stamped with `evidence.capability = map_relationships`: a measurement in
    the opposite direction to the one taken, which `is_predictive()` would then
    license a model on.
    """
    reversed_claim = map_relationships(
        ordered_file, claims=[{"source": "follow", "target": "lead", "claim": "drives"}])
    rel = _edge(reversed_claim, "lead", "follow")["relationship"]
    assert (rel["source"], rel["target"]) == ("follow", "lead"), "the user's words, kept"
    assert rel["claim"] == "drives"
    assert rel["verdict"] == "reflects", rel
    assert rel["verdict"] not in PREDICTIVE_VERDICTS
    assert not Relationship(**rel).is_predictive()
    assert Relationship(**rel).as_claim() == "REFLECTS: follow -> lead"

    # Written the way the clock measured it, the verdict is unchanged -- the
    # re-orientation is a mirror, not a blanket downgrade.
    as_measured = map_relationships(
        ordered_file, claims=[{"source": "lead", "target": "follow", "claim": "drives"}])
    assert _edge(as_measured, "lead", "follow")["relationship"]["verdict"] == "predicts"


def test_the_word_drives_never_comes_from_a_measurement(confounded, direct):
    """'X drives Y' may appear only where a USER put it."""
    for frame in (confounded, direct):
        result = map_relationships(frame)
        assert result["map"], "fixture must produce edges for the per-edge half to mean anything"
        for edge in result["map"]:
            prose = " ".join([
                edge["conditioning_detail"], edge["direction_detail"],
                edge["not_causal_reason"], str(edge["direction"] or ""),
            ]).lower()
            for word in (" drives ", " causes ", " caused by ", " because of "):
                assert word not in prose, (word, edge)
        assert " drives " not in result["summary"].lower()


# ----------------------------------------------------------------------
# EVERY EDGE CARRIES ITS EPISTEMIC STATUS
# ----------------------------------------------------------------------
def test_every_edge_carries_its_non_causal_caveat(confounded, direct, tmp_path):
    frames = [confounded, direct]
    for frame in frames:
        result = map_relationships(frame)
        assert result["map"]
        for edge in result["map"]:
            reason = edge.get("not_causal_reason")
            assert reason and "causation" in reason, edge
            # The caveat must describe THIS edge, not be one constant pasted on.
            if edge["survives"] is False:
                assert "stop moving together" in reason
            elif edge["survives"] is True:
                assert "held fixed" in reason
            else:
                assert "may account for all of it" in reason


def test_the_caveat_cannot_be_dropped_by_a_consumer(confounded):
    """It is built in `to_dict`, not stored, so there is no way to omit it."""
    edge = relationships.Edge(a="x", b="y", strength=0.9, n=100)
    assert "not_causal_reason" not in edge.__dataclass_fields__
    assert "causation" in edge.to_dict()["not_causal_reason"]


# ----------------------------------------------------------------------
# n, AND THE BOUND
# ----------------------------------------------------------------------
def test_a_pair_with_too_few_rows_reports_n_and_is_not_ranked_as_strong():
    rng = np.random.default_rng(2)
    x = rng.normal(0, 1, 12)
    tiny = pd.DataFrame({"x": x, "y": x * 2 + rng.normal(0, 0.1, 12)})
    result = map_relationships(tiny)
    assert result["map"] == []
    assert len(result["underpowered"]) == 1
    entry = result["underpowered"][0]
    assert entry["n"] == 12
    assert entry["strength"] > 0.9, "the association is real-looking; that is the point"
    assert "12 rows" in entry["reason"]


def test_n_is_reported_on_every_edge(confounded):
    edges = map_relationships(confounded)["map"]
    # Without this, the loop below asserts nothing the moment anything upstream
    # empties the map, and reads as coverage while providing none.
    assert edges, "the confounded fixture must produce edges"
    for edge in edges:
        assert edge["n"] == 600


def test_the_bound_is_reported_and_names_what_it_skipped(confounded):
    result = map_relationships(confounded, max_pairs=2, max_conditioned=1)
    budget = result["budget"]
    assert budget["bound"] is True
    assert budget["pairs_possible"] == 3
    assert budget["pairs_scored"] == 2
    assert budget["skipped_scoring"], "the unscored pair must be NAMED"
    assert all(len(pair) == 2 for pair in budget["skipped_scoring"])
    assert "incomplete" in budget["note"]
    assert "budget" in result["summary"]
    # ...and a pair past the conditioning cap says so on the edge itself.
    unconditioned = [e for e in result["map"] if e["survives"] is None]
    assert unconditioned
    assert any("budget" in e["conditioning_detail"] for e in unconditioned)


def test_an_empty_map_under_a_bound_budget_is_not_reported_as_independence(independent):
    """The summary must not count pairs it never looked at as pairs it examined.

    This is the blocker: an empty map and a bound budget together mean "the
    pairs that were scored showed nothing AND some were never scored", and the
    two halves read very differently. Reporting the POSSIBLE pair count as the
    examined one turns 7 unmeasured pairs into 7 measured non-findings, in the
    one sentence the agent loop puts before the JSON body.
    """
    result = map_relationships(independent, max_pairs=3)
    assert result["map"] == []
    assert result["budget"]["bound"] is True
    assert result["budget"]["pairs_scored"] == 3
    assert result["budget"]["pairs_possible"] == 10

    summary = result["summary"]
    assert "3 of 10 pairs examined" in summary, summary
    # The possible count must never stand alone as the examined one.
    assert "(10 pairs examined" not in summary, summary
    # The independence sentence is a claim about pairs that were MEASURED.
    assert "look independent of one another" not in summary, summary
    assert "never scored" in summary, summary
    # And the bound is stated here exactly as it is on a non-empty map.
    assert "budget" in summary, summary


def test_the_return_fits_the_observation_channel_it_is_read_through():
    """A payload over the caller's limit is cut mid-JSON, and a slice cannot
    count what it cut -- so the trimming happens in this module, where it can.

    `agent_loop` builds `summary + "\\n\\n" + json.dumps(out, indent=2)` and
    slices it to MAX_OBSERVATION_CHARS. Ten numeric columns used to produce
    ~31KB: the model got 4 of 25 edges, no `budget` key at all, and a body that
    raised JSONDecodeError. The reconstruction below is that same body.
    """
    from app.engines.agent_loop import MAX_OBSERVATION_CHARS

    assert relationships.MAX_RETURN_CHARS <= MAX_OBSERVATION_CHARS, (
        "this module's byte budget is a second copy of the loop's observation limit; "
        "they have drifted")

    rng = np.random.default_rng(7)
    n = 400
    base = rng.normal(0, 1, n)
    wide = pd.DataFrame({f"c{i}": base * (0.3 + 0.1 * i) + rng.normal(0, 1, n) for i in range(10)})

    result = map_relationships(wide)
    assert result["map"], "the frame must produce edges for this test to mean anything"
    body = result["summary"] + "\n\n" + json.dumps(result, indent=2, default=str)
    assert len(body) <= MAX_OBSERVATION_CHARS, len(body)
    # What the model actually receives still parses, and still carries the key
    # that says what was left out.
    parsed = json.loads(body[len(result["summary"]) + 2:])
    dropped = parsed["budget"]["payload_trimmed"]
    assert dropped, "this frame is over the limit; the trim must be recorded"
    # The count of dropped edges is EXACT, not "some": dropped + kept is the
    # number of edges the run actually measured.
    counts = re.search(r"(\d+) of (\d+) edges", " ".join(dropped))
    assert counts, dropped
    assert int(counts.group(1)) + len(parsed["map"]) == int(counts.group(2))
    # ...and the sentence saying so is in the part no slice can reach.
    assert "NOT named in it" in result["summary"]
    assert "map fewer columns" in result["summary"], "a trim must say what to do instead"


def test_an_untrimmed_payload_says_it_was_not_trimmed(confounded):
    """Absence is a value: `payload_trimmed` is always present, and empty means
    nothing was dropped -- not "this version could not tell you"."""
    assert map_relationships(confounded)["budget"]["payload_trimmed"] == []


def test_an_unbound_run_says_nothing_was_skipped(confounded):
    budget = map_relationships(confounded)["budget"]
    assert budget["bound"] is False
    assert budget["skipped_scoring"] == [] and budget["skipped_conditioning"] == []
    assert "nothing was skipped" in budget["note"]


# ----------------------------------------------------------------------
# NON-VACUITY
# ----------------------------------------------------------------------
def test_independent_columns_produce_an_empty_map_not_a_ranking_of_noise(independent):
    result = map_relationships(independent)
    assert result["status"] == "ok"
    assert result["map"] == [], result["map"]
    assert len(result["columns_used"]) == 5
    assert "independent" in result["summary"]
    # The emptiness is stated, not implied by a missing key.
    assert "10 pairs examined" in result["summary"]


def test_an_identifier_column_is_excluded_and_the_exclusion_is_stated(confounded):
    framed = confounded.copy()
    framed.insert(0, "row_id", range(len(framed)))
    result = map_relationships(framed)
    assert "row_id" not in result["columns_used"]
    skipped = {c["column"]: c["reason"] for c in result["columns_skipped"]}
    assert "identifier" in skipped["row_id"]


def test_a_huge_categorical_grid_is_not_materialised(monkeypatch):
    frame = pd.DataFrame({
        "left": [f"left-{i % 40}" for i in range(200)],
        "right": [f"right-{i % 40}" for i in range(200)],
    })
    monkeypatch.setattr(multivariate, "MAX_CATEGORICAL_ASSOCIATION_CELLS", 100)

    def fail_crosstab(*_args, **_kwargs):
        raise AssertionError("pd.crosstab should not run for an oversized grid")

    monkeypatch.setattr(pd, "crosstab", fail_crosstab)

    assert multivariate.association_strength(frame, "left", "right") is None
    result = map_relationships(frame, max_chars=0)
    reasons = [item["reason"] for item in result["unscored"]]
    assert any("above the 100 safety cap" in reason for reason in reasons)


# ----------------------------------------------------------------------
# DRIFT: the conditioning vocabulary has two copies and must not diverge
# ----------------------------------------------------------------------
def test_every_verdict_check_sign_reversal_can_return_is_classified():
    """`VANISHES`/`SURVIVES`/`UNDETERMINED` partition the verdicts that
    `multivariate.check_sign_reversal` actually assigns.

    A verdict added there and not here would fall through to "not established"
    and be silently reported as unmeasured -- so this reads the assignments out
    of that function's source and fails mechanically when the two disagree.
    """
    source = code_text(inspect.getsource(multivariate.check_sign_reversal))
    emitted = set(re.findall(r'out\["verdict"\]\s*=\s*"(\w+)"', source))
    assert emitted, "the scan found no verdict assignments; the pattern has rotted"
    classified = relationships.VANISHES | relationships.SURVIVES | relationships.UNDETERMINED
    assert emitted <= classified, f"unclassified verdict(s): {sorted(emitted - classified)}"
    assert classified <= emitted | {"inconclusive"}, (
        f"classified a verdict that cannot be returned: {sorted(classified - emitted)}")


# ----------------------------------------------------------------------
# MUTATION LOG -- every guard above was broken, seen to fail, and restored
# ----------------------------------------------------------------------
# A guard nobody has seen fail is not a guard, so each of these was applied to
# `relationships.py` (or `multivariate.py`), run, and reverted. The named test
# is the one that failed; nothing else did unless listed.
#
#   `if verdict in VANISHES` -> `if False`   the confounded pair came back
#       survives=None            -> ..._through_a_confounder_vanishes
#   `if verdict in SURVIVES` -> `if False`   -> ..._direct_pair_survives_conditioning
#   arrow defaulted to f"{a} precedes {b}", source "association"
#       -> ..._unordered_file_carries_a_direction, ..._only_ever_time_or_user,
#          ..._claim_and_never_as_a_verdict
#   `verdict=verdict` -> `verdict=("predicts" if claim else verdict)`
#       -> ..._claim_and_never_as_a_verdict
#   `not_causal_reason` built from one constant instead of the edge's layers
#       -> ..._carries_its_non_causal_caveat
#   `not_causal_reason` made a stored, defaultable field
#       -> ..._cannot_be_dropped_by_a_consumer, ..._carries_its_non_causal_caveat,
#          ..._clock_is_what_licenses_an_arrow
#   the `n >= min_rows` clause dropped from the strong filter
#       -> ..._too_few_rows_reports_n_and_is_not_ranked_as_strong
#   over-budget pairs `continue`d without being appended to `skipped`
#       -> ..._bound_is_reported_and_names_what_it_skipped
#   `min_strength` defaulted to 0.0  -> ..._empty_map_not_a_ranking_of_noise
#   `survives` defaulted to False instead of None
#       -> ..._three_state_not_a_boolean, ..._bound_is_reported...
#   multivariate's "stable" verdict renamed "steady"
#       -> ..._every_verdict_check_sign_reversal_can_return_is_classified
#   "still move together" reworded to "drives" in the SURVIVES detail
#       -> ..._word_drives_never_comes_from_a_measurement
#   the `is_identifier_like` branch in `_usable_columns` disabled
#       -> ..._identifier_column_is_excluded_and_the_exclusion_is_stated
#
# Second pass -- the three defects the first pass's guards did not cover:
#   `_summary`'s empty branch reporting POSSIBLE pairs as examined (its own
#       `pairs`, ignoring how many were scored)
#       -> ..._empty_map_under_a_bound_budget_is_not_reported_as_independence
#   `verdict=as_written` -> `verdict=verdict`, i.e. the measured a->b verdict
#       read out of slots the user filled b->a
#       -> ..._user_claim_cannot_reverse_a_measured_direction
#   `_fit_to_channel` returning `out` untouched
#       -> ..._return_fits_the_observation_channel_it_is_read_through
#   `budget["payload_trimmed"]` dropped from the returned dict
#       -> ..._untrimmed_payload_says_it_was_not_trimmed, ..._fits_the_observation_channel
