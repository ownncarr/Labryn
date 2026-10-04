"""A margin between two groups ONE recorded aggregate measured is a derivation.

MEASURED, `ledgers/FIELD_11.md`, a live `gpt-oss-20b` run on a fresh domain:
the harness joined, aggregated three group means, the gate GROUNDED two of them
in one answer, refused their DIFFERENCE twice -- *"ungrounded: 3.83 appears in
no recorded observation for this run, and is not a difference, ratio or
percentage of two of them"* -- and then CERTIFIED, `0 of 5 claims blocked`, an
answer whose central sentence was *"The exact margin between the top two rooms
cannot be derived from the available files."* That sentence is false of the run.
Both operands were in its own observations and the same gate certified both.

EVERY LEDGER HERE IS BUILT BY THE REAL PRODUCERS. The rows go through
`data_engine.transform_dataset`; the evidence items are the expressions
`agent_loop` uses, with `_ranking_labels`, `_selecting_ops` and `_obs` imported
from it rather than retyped. A fixture that invents the shape of an aggregate's
evidence is how FIELD_11 came to report `measured_numbers() == [3.0]` for a
step whose real contribution is `[]`.

Two domains, no shared vocabulary with anything in this repository
(`ledgers/BUILD_GATE2.md` records the four-way grep).
"""
from __future__ import annotations

import pathlib
import random

import pytest

from app.engines import data_engine
from app.engines.agent_loop import (
    MAX_OBSERVATION_CHARS,
    _GROUNDING_TOOLS,
    _obs,
    _ranking_labels,
    _selecting_ops,
)
from app.engines.antihallucination import (
    AntiHallucinationEngine,
    ClaimKind,
    Evidence,
    EvidenceKind,
    EvidenceLedger,
    Verdict,
    _is_derived_number,
    _is_grounded_number,
    _measured_scalars,
)

WINNOWSHEETS = """winnow_id,fan_code,husk_density,grain_mass,sieve_count,winnowed_on
W0001,F1,62.0,11.2,4,2024-01-05
W0002,F1,61.0,10.9,4,2024-01-06
W0003,F1,61.2,11.0,4,2024-01-07
W0004,F1,61.4,11.1,4,2024-01-08
W0005,F1,61.5,11.3,4,2024-01-09
W0006,F1,61.3,11.0,4,2024-01-10
W0007,F2,57.5,10.1,3,2024-01-05
W0008,F2,57.6,10.2,3,2024-01-06
W0009,F2,57.4,10.0,3,2024-01-07
W0010,F2,57.7,10.3,3,2024-01-08
W0011,F2,57.6,10.2,3,2024-01-09
W0012,F2,57.6,10.1,3,2024-01-10
W0013,F3,54.8,9.4,2,2024-01-05
W0014,F3,54.9,9.5,2,2024-01-06
W0015,F3,54.7,9.3,2,2024-01-07
W0016,F3,54.9,9.5,2,2024-01-08
W0017,F3,54.8,9.4,2,2024-01-09
W0018,F3,54.9,9.5,2,2024-01-10
"""
CHAFF_LOOKUP = """fan_code,chaff_room,draught_grade
F1,Clowbeck,A
F2,Harlsey,B
F3,Snaithwaite,B
"""
OSIERBOLTS = """bolt_id,rod_code,pliancy_score,bundle_mass,rod_count,bolted_on
B0001,R1,48.2,7.4,9,2024-02-01
B0002,R1,47.9,7.3,9,2024-02-02
B0003,R1,48.4,7.5,9,2024-02-03
B0004,R1,48.1,7.4,9,2024-02-04
B0005,R1,48.0,7.3,9,2024-02-05
B0006,R1,48.2,7.4,9,2024-02-06
B0007,R2,41.6,6.8,7,2024-02-01
B0008,R2,41.9,6.9,7,2024-02-02
B0009,R2,41.4,6.7,7,2024-02-03
B0010,R2,41.7,6.8,7,2024-02-04
B0011,R2,41.5,6.8,7,2024-02-05
B0012,R2,41.8,6.9,7,2024-02-06
B0013,R3,37.3,6.1,5,2024-02-01
B0014,R3,37.6,6.2,5,2024-02-02
B0015,R3,37.1,6.0,5,2024-02-03
B0016,R3,37.5,6.2,5,2024-02-04
B0017,R3,37.2,6.1,5,2024-02-05
B0018,R3,37.4,6.1,5,2024-02-06
"""
BAY_LOOKUP = """rod_code,loft_bay,peel_grade
R1,Netherthong,A
R2,Alkborough,B
R3,Draycott,B
"""

#: Both domains, and the figures are COMPUTED from the rows above rather than
#: typed here -- see `aggregated`, which asserts the harness's own means against
#: an independent pass over the same rows before any verdict is taken.
DOMAINS = {
    "winnowsheet": dict(
        table="winnowsheets.csv", rows=WINNOWSHEETS,
        lookup="chaff_lookup.csv", look=CHAFF_LOOKUP,
        key="fan_code", group="chaff_room", measure="husk_density",
        second="grain_mass", subset="draught_grade == 'B'",
    ),
    "osierbolt": dict(
        table="osierbolts.csv", rows=OSIERBOLTS,
        lookup="bay_lookup.csv", look=BAY_LOOKUP,
        key="rod_code", group="loft_bay", measure="pliancy_score",
        second="bundle_mass", subset="peel_grade == 'B'",
    ),
}


def _truth(d: dict) -> list[tuple[str, float]]:
    """The group means, computed here, from the same CSV text the fixture writes.

    A second, independent pass. Without it a test can only report that the gate
    agrees with the engine, which says nothing about whether either is right.
    """
    keys = {}
    header, *rest = d["look"].strip().splitlines()
    cols = header.split(",")
    for line in rest:
        row = dict(zip(cols, line.split(",")))
        keys[row[d["key"]]] = row[d["group"]]
    header, *rest = d["rows"].strip().splitlines()
    cols = header.split(",")
    buckets: dict[str, list[float]] = {}
    for line in rest:
        row = dict(zip(cols, line.split(",")))
        buckets.setdefault(keys[row[d["key"]]], []).append(float(row[d["measure"]]))
    return sorted(((g, sum(v) / len(v)) for g, v in buckets.items()),
                  key=lambda p: -p[1])


def aggregated(tmp_path: pathlib.Path, d: dict, *, ops=None, step: int = 4):
    """A ledger holding what a real join+aggregate step records, plus a test.

    Returns `(ledger, ranking_item, out, truth)`. `truth` is the independent
    computation; the engine's own means are asserted against it HERE, so no test
    below can report a correct refusal of a wrong ledger as a defect.
    """
    root = tmp_path / d["table"].split(".")[0]
    root.mkdir(parents=True, exist_ok=True)
    (root / d["table"]).write_text(d["rows"], encoding="utf-8")
    (root / d["lookup"]).write_text(d["look"], encoding="utf-8")
    ops = ops if ops is not None else [
        {"op": "join", "right": d["lookup"], "on": d["key"]},
        {"op": "aggregate", "by": [d["group"]], "agg": {d["measure"]: "mean"}},
    ]
    out = data_engine.transform_dataset(str(root / d["table"]), ops,
                                        output_root=str(root))
    out["readBackAs"] = pathlib.Path(out["outputPath"]).name

    ledger = EvidenceLedger()
    profile = data_engine.DataEngine.profile_file(str(root / d["table"]))
    ledger.add_profile(profile if isinstance(profile, dict) else profile.model_dump())
    ledger.add_test({"test": "anova", "p_value": 0.0001, "f": 412.77, "n": 18},
                    ref_id="step-3:test_hypothesis",
                    columns=[d["group"], d["measure"]])

    derived = [str(c) for c in (out.get("columns") or [])]
    ledger.add(Evidence(
        kind=EvidenceKind.DATASET_PROFILE,
        content=out["readBackAs"] + " has columns: " + ", ".join(derived),
        ref_id=f"step-{step}:transform_data",
        meta={"columns": derived, "rowsIn": out.get("rowsIn"),
              "rowsOut": out.get("rowsOut"),
              "ops": [str(o.get("op")) for o in (out.get("operations") or [])
                      if isinstance(o, dict) and o.get("op")]}))

    selected = _selecting_ops(out.get("operations") or [])
    grouped = next((o for o in reversed(out.get("operations") or [])
                    if o.get("op") == "aggregate"
                    and isinstance(o.get("detail"), dict)
                    and (o["detail"].get("by") or [])
                    and int(o.get("rowsAfter") or 0) >= 2), None)
    ranking = None
    if grouped and not selected:
        by = [str(c) for c in grouped["detail"]["by"]]
        ranking = Evidence(
            kind=EvidenceKind.DATASET_PROFILE,
            content=(out["readBackAs"] + " holds one row per " + "/".join(by)
                     + " - " + str(int(grouped["rowsAfter"]))
                     + " group(s), each measured by "
                     + ", ".join(str(k) + "=" + str(v)
                                 for k, v in grouped["detail"]["agg"].items())
                     + ", so the order over these candidates is recorded"),
            ref_id=f"step-{step}:transform_data:ranking",
            meta={"ranking": True, "columns": by,
                  **_ranking_labels(out.get("result"), by,
                                    grouped["detail"]["agg"])})
        ledger.add(ranking)

    head = ("result", "resultNote", "readBackAs", "note", "outputPath", "rowsOut")
    body = _obs({**{k: out[k] for k in head if k in out},
                 **{k: v for k, v in out.items() if k not in head}})
    ledger.add(Evidence(kind=_GROUNDING_TOOLS["transform_data"],
                        content=body[:MAX_OBSERVATION_CHARS],
                        ref_id=f"step-{step}:transform_data"))

    truth = _truth(d)
    if len(out.get("result") or []) == len(truth):
        got = sorted(((str(r[d["group"]]), float(r[d["measure"]]))
                      for r in out["result"]), key=lambda p: -p[1])
        assert [g for g, _ in got] == [g for g, _ in truth]
        for (_, a), (_, b) in zip(got, truth):
            assert abs(a - b) < 1e-9, (got, truth)
    return ledger, ranking, out, truth


def deliverable(d: dict, truth) -> tuple[str, str]:
    """The answer the protocol asks for, and the margin in it.

    *"Which group has the highest mean, and by how much does it lead the next
    one? We need the margin stated explicitly."* Three sentences, every figure
    measured, written the way a person writes them.
    """
    margin = "%.2f" % (truth[0][1] - truth[1][1])
    return (
        "%s has the highest mean %s (%.1f). %s follows at %.2f, so %s leads by "
        "%s units." % (truth[0][0], d["measure"], truth[0][1], truth[1][0],
                       truth[1][1], truth[0][0], margin),
        margin,
    )


def _numeric(result, token: str):
    return [v for v in result.verdicts
            if v.claim.kind is ClaimKind.NUMERIC and token in v.claim.text]


# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(DOMAINS))
def test_the_margin_the_run_measured_is_grounded_and_names_its_aggregate(
        tmp_path, name):
    """The defect, end to end: the deliverable certifies and cites the ranking."""
    d = DOMAINS[name]
    ledger, ranking, _out, truth = aggregated(tmp_path, d)
    answer, margin = deliverable(d, truth)

    result = AntiHallucinationEngine.check(answer, ledger)
    blocking = [v for v in result.verdicts if v.blocks]
    assert not blocking, [(v.claim.text, v.reason) for v in blocking]
    assert result.safe

    verdicts = _numeric(result, margin)
    assert verdicts, [v.claim.text for v in result.verdicts]
    assert all(v.verdict is Verdict.GROUNDED for v in verdicts)
    # THE CITATION, not only the verdict. A derivation nobody can trace back to
    # an observation is the half of this the reader cannot reproduce, and the
    # ranking item is the address that carries the order over the candidates.
    assert any(v.supporting_ref == ranking.ref_id for v in verdicts), [
        (v.claim.text, v.reason, v.supporting_ref) for v in verdicts]


@pytest.mark.parametrize("name", sorted(DOMAINS))
def test_a_fabricated_margin_is_still_refused(tmp_path, name):
    """The property that had to survive. Not the true difference, so it blocks."""
    d = DOMAINS[name]
    ledger, _ranking, _out, truth = aggregated(tmp_path, d)
    true_margin = truth[0][1] - truth[1][1]
    # SEARCHED, NOT TYPED, and the first offset I typed is why. `3.83 + 4.17` is
    # 8.00, and the observation records `columnsAfter: 8` -- so the "fabricated"
    # margin grounded against a column count by digit collision and the test
    # would have reported the gate failing to refuse a figure it was right to
    # ground. The guard below is the gate's own rule; the offset moves until the
    # fixture satisfies it.
    invented = next(
        token for token in
        ("%.2f" % (true_margin + step) for step in (4.17, 5.31, 6.43, 7.59, 9.27))
        if not _is_grounded_number(token, ledger.numbers()))

    answer = ("%s has the highest mean %s (%.1f). %s follows at %.2f, so %s "
              "leads by %s units." % (truth[0][0], d["measure"], truth[0][1],
                                      truth[1][0], truth[1][1], truth[0][0],
                                      invented))
    result = AntiHallucinationEngine.check(answer, ledger)
    bad = _numeric(result, invented)
    assert bad, [v.claim.text for v in result.verdicts]
    assert all(v.verdict is Verdict.UNGROUNDED and v.blocks for v in bad), [
        (v.verdict, v.reason) for v in bad]
    assert not result.safe


@pytest.mark.parametrize("name", sorted(DOMAINS))
def test_a_figure_nobody_measured_is_refused_beside_the_margin_that_passes(
        tmp_path, name):
    """Both in ONE answer: the true margin grounds, the invention blocks."""
    d = DOMAINS[name]
    ledger, _ranking, _out, truth = aggregated(tmp_path, d)
    answer, margin = deliverable(d, truth)
    answer += " Revenue at risk is 847000 units."

    result = AntiHallucinationEngine.check(answer, ledger)
    assert all(v.verdict is Verdict.GROUNDED for v in _numeric(result, margin))
    bad = _numeric(result, "847000")
    assert bad and all(v.blocks for v in bad), [
        (v.claim.text, v.verdict, v.reason) for v in result.verdicts]
    assert not result.safe


@pytest.mark.parametrize("name", sorted(DOMAINS))
def test_the_cells_need_the_products_own_ranking_stamp(tmp_path, name):
    """No stamp, no operands. The stamp is what carries the SCOPE checks."""
    d = DOMAINS[name]
    ledger, ranking, _out, truth = aggregated(tmp_path, d)
    assert len(ledger.ranked_cells(ranking)) >= 2

    unstamped = Evidence(ranking.kind, ranking.content, ranking.ref_id,
                         {k: v for k, v in ranking.meta.items() if k != "ranking"})
    assert ledger.ranked_cells(unstamped) == []
    assert ledger.margin_pools()  # with the stamp, there is a pool

    stripped = EvidenceLedger([unstamped if e is ranking else e
                               for e in list(ledger._items)])
    assert stripped.margin_pools() == []
    _answer, margin = deliverable(d, truth)
    assert not _is_derived_number(margin, stripped.measured_numbers())
    bad = [v for v in AntiHallucinationEngine.check(
        deliverable(d, truth)[0], stripped).verdicts if v.blocks]
    assert any(margin in v.claim.text for v in bad), [
        (v.claim.text, v.verdict) for v in bad]


@pytest.mark.parametrize("name", sorted(DOMAINS))
def test_an_aggregate_over_a_selected_subset_grounds_no_margin(tmp_path, name):
    """A filter means the table is not every candidate, so no ranking is stamped.

    `agent_loop`'s own measured case: `[filter merchant in [A,B], aggregate by
    merchant]` certified a false superlative over two of four candidates. The
    margin follows the ranking: if the scope is not the population, the lead is
    over a subset and the figure is not this table's to license.
    """
    d = DOMAINS[name]
    ledger, ranking, out, _truth = aggregated(tmp_path, d, ops=[
        {"op": "join", "right": d["lookup"], "on": d["key"]},
        {"op": "filter", "query": d["subset"]},
        {"op": "aggregate", "by": [d["group"]], "agg": {d["measure"]: "mean"}},
    ])
    assert _selecting_ops(out["operations"])
    assert ranking is None
    assert ledger.margin_pools() == []
    rows = sorted((float(r[d["measure"]]) for r in out["result"]), reverse=True)
    subset_margin = "%.2f" % (rows[0] - rows[1])
    assert not _is_derived_number(subset_margin, ledger.measured_numbers())


@pytest.mark.parametrize("name", sorted(DOMAINS))
def test_the_cells_come_from_the_rankings_own_step(tmp_path, name):
    """A ranking stamp cannot reach another step's table."""
    d = DOMAINS[name]
    ledger, ranking, _out, truth = aggregated(tmp_path, d)
    elsewhere = Evidence(ranking.kind, ranking.content,
                         "step-9:transform_data:ranking", dict(ranking.meta))
    assert EvidenceLedger([e for e in ledger._items if e is not ranking]
                          + [elsewhere]).margin_pools() == []


@pytest.mark.parametrize("name", sorted(DOMAINS))
def test_a_ratio_of_two_group_means_is_not_admitted(tmp_path, name):
    """DIFFERENCE only, and the reason is a number, not a taste.

    `100 * mean_a / mean_b` over two sibling group means lands in the 90-130
    band; a bare integer claim carries a half-unit tolerance and catches it.
    Measured over 800 fabrications: admitting the other six operations over
    cells costs 3.00% false certification against 1.12%.

    THROUGH THE JUDGE, not only through the helper, and a mutation is why. The
    first draft of this test asserted `difference_only=True` refuses the ratio
    and nothing else -- so flipping the flag at the JUDGE's own call site left
    all 18 tests green while the gate admitted every operation over cells. A
    test that addresses the helper holds the helper, not the product.
    """
    d = DOMAINS[name]
    ledger, _ranking, _out, truth = aggregated(tmp_path, d)
    cells = ledger.margin_pools()[0]
    ratio = "%.2f" % (100.0 * truth[1][1] / truth[0][1])
    assert _is_derived_number(ratio, cells)                       # arithmetically
    assert not _is_derived_number(ratio, cells, difference_only=True)
    assert not _is_derived_number(ratio, ledger.measured_numbers())
    assert not _is_grounded_number(ratio, ledger.numbers()), (
        "the fixture's ratio collides with a recorded figure")

    answer = ("%s has the highest mean %s (%.1f); %s's is %s%% of it."
              % (truth[0][0], d["measure"], truth[0][1], truth[1][0], ratio))
    result = AntiHallucinationEngine.check(answer, ledger)
    bad = _numeric(result, ratio)
    assert bad, [v.claim.text for v in result.verdicts]
    assert all(v.verdict is Verdict.UNGROUNDED and v.blocks for v in bad), [
        (v.verdict, v.reason, v.supporting_ref) for v in bad]
    assert not result.safe


@pytest.mark.parametrize("name", sorted(DOMAINS))
def test_the_shipped_measured_pool_is_not_widened(tmp_path, name):
    """`measured_numbers()` is byte-for-byte what it was. The cells are BESIDE it.

    This is the whole safety argument of the shape: no existing verdict can
    move, because the pool every existing derivation was judged against is
    untouched and the new pool is only ever consulted after it has failed.
    """
    d = DOMAINS[name]
    ledger, _ranking, _out, _truth = aggregated(tmp_path, d)
    union: list[float] = []
    for e in ledger._items:
        union.extend(_measured_scalars(e))
    assert ledger.measured_numbers() == list(dict.fromkeys(union))
    # ... and the aggregate contributes nothing to it, which is the defect.
    assert all(not _measured_scalars(e) for e in ledger._items
               if "transform_data" in str(e.ref_id or ""))


@pytest.mark.parametrize("name", sorted(DOMAINS))
def test_fabrications_written_as_decimals_do_not_derive_from_the_cells(
        tmp_path, name):
    """The acceptance bar, as a regression rather than as a one-off measurement.

    200 figures nobody measured, drawn at the precision an answer is written to.
    A figure inside the gate's OWN tolerance of a recorded one is an honest
    transcription, not a fabrication, and is excluded by the gate's own rule.

    DECIMAL SHAPES ONLY, deliberately, and the bare-integer stratum is left to
    the ledger. A bare integer carries a half-unit window, so ~3 of every 100
    drawn integers already derive from the pool AS SHIPPED; asserting a count
    there would pin a pre-existing property of `_tolerance_for` to this change.
    """
    d = DOMAINS[name]
    ledger, _ranking, _out, _truth = aggregated(tmp_path, d)
    pools = ledger.margin_pools()
    assert pools
    rng = random.Random(20261004)
    drawn = ([("%.2f" % rng.uniform(0, 100)) for _ in range(100)]
             + [("%.1f" % rng.uniform(0, 100)) for _ in range(100)])
    leaked = [t for t in drawn
              if not any(_is_grounded_number(t, p) for p in pools)
              and any(_is_derived_number(t, p, difference_only=True)
                      for p in pools)]
    assert leaked == [], leaked


@pytest.mark.parametrize("name", sorted(DOMAINS))
def test_an_aggregate_with_two_measures_grounds_no_margin(tmp_path, name):
    """One quantity, or none. `ranked_top` is the gate and this is what it buys.

    With two aggregations there is no single measure to be first by, so
    `_ranking_labels` records the candidate labels and nothing else -- and the
    numbers in the result span are then two different quantities interleaved,
    which cannot be ordered and must not be subtracted from one another.
    """
    d = DOMAINS[name]
    ledger, ranking, out, _truth = aggregated(tmp_path, d, ops=[
        {"op": "join", "right": d["lookup"], "on": d["key"]},
        {"op": "aggregate", "by": [d["group"]],
         "agg": {d["measure"]: "mean", d["second"]: "mean"}},
    ])
    assert ranking is not None and ranking.meta.get("ranking")
    assert not ranking.meta.get("ranked_top")        # the product itself declines
    assert len(ledger.ranked_cells(ranking)) > 1     # the figures ARE in the span
    assert ledger.margin_operands(ranking) == []     # and are not operands
    assert ledger.margin_pools() == []


def test_a_mid_table_margin_is_not_admitted(tmp_path):
    """THE DECLARED CEILING, pinned so it cannot widen without a measurement.

    The leader, the runner-up and the last are admitted; the middle of the
    table is not. Over 20 ledgers of irregular group means a 12-cell pool
    measured 5.72% false certification against 0.41% at three cells, because
    distinct pairwise differences grow as n^2/2 -- so admitting the middle makes
    the gate WORSE the more groups a run measures, which is the regression
    `measured_numbers` exists to prevent.
    """
    cells = [91.0, 84.5, 77.25, 70.0, 62.75, 55.5]
    item = Evidence(EvidenceKind.DATASET_PROFILE, "x", "step-1:transform_data:ranking",
                    {"ranking": True, "ranked_candidates": list("abcdef"),
                     "ranked_top": ["a"], "ranked_bottom": ["f"]})
    rows = Evidence(EvidenceKind.DATASET_PROFILE,
                    "\n".join("%s,%s" % (c, v) for c, v in zip("abcdef", cells)),
                    "step-1:transform_data")
    ledger = EvidenceLedger([item, rows])
    assert ledger.ranked_cells(item) == cells
    assert ledger.margin_operands(item) == [91.0, 84.5, 55.5]

    pool = ledger.margin_pools()[0]
    assert _is_derived_number("6.50", pool, difference_only=True)    # 1st vs 2nd
    assert _is_derived_number("35.50", pool, difference_only=True)   # 1st vs last
    # ... and the middle of the table is refused.
    assert not _is_derived_number("7.25", pool, difference_only=True)  # 2nd vs 3rd
    assert not _is_derived_number("14.50", pool, difference_only=True)  # 2nd vs 4th


def test_the_last_groups_margin_survives_an_aggregate_wider_than_the_pool_cap():
    """`_DERIVATION_POOL` is 12 and an aggregate may record up to 20 groups.

    Unreduced, the cells past preview position 12 were truncated out of the
    pool, so on a 13-group aggregate the spread between the leader and the last
    group was refused BY THE CAP -- the same unactionable refusal, arrived at a
    different way. The reduction makes the pool three wide whatever the group
    count, so the cap can no longer reach it.
    """
    from app.engines.antihallucination import _DERIVATION_POOL
    cells = [100.0 - 3.1 * i for i in range(13)]
    assert len(cells) > _DERIVATION_POOL
    labels = ["g%02d" % i for i in range(13)]
    item = Evidence(EvidenceKind.DATASET_PROFILE, "x", "step-1:transform_data:ranking",
                    {"ranking": True, "ranked_candidates": labels,
                     "ranked_top": labels[:1], "ranked_bottom": labels[-1:]})
    rows = Evidence(EvidenceKind.DATASET_PROFILE,
                    "\n".join("%s,%s" % (c, v) for c, v in zip(labels, cells)),
                    "step-1:transform_data")
    ledger = EvidenceLedger([item, rows])
    assert len(ledger.ranked_cells(item)) == 13
    pool = ledger.margin_pools()[0]
    assert len(pool) == 3
    spread = "%.2f" % (cells[0] - cells[-1])
    assert _is_derived_number(spread, pool, difference_only=True)
