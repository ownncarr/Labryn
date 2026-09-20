"""BUILDER-J2 — the two items handed over verbatim, pinned by execution.

ITEM 1. `app/engines/statname.py` landed at 6ed30a9 as a finished, tested,
read-only verifier that **nothing imported**. A verifier no caller reaches
cannot fire, so its measured record — 1 fire in 234 recorded runs, 0 false
positives — was a record of what it WOULD have found. It is wired now, at the
ONE return in the loop's finish, beside `bindings` and `objective` and for the
same reason: every door must file the same row, or a rate computed off the
field is measured only over the answers that got past the gate.

ITEM 2. **The store and the evidence FILE disagreed in richness, and the
evidence file is what a checker reads.** A `statistical_test` item recorded no
input path, so two tests over two different files were the same artifact row; a
`transform_data` item recorded no ops and no row counts, so a filter that
halved the data and a `derive` that added a column were the same artifact row.
Both facts were in `run_nodes.attrs` in the store and in nothing a reader sees.
That is why a zero measured off these files can be a zero of INSTRUMENTATION.

THE ONE HARD CONSTRAINT, and it is a Gate 1 exposure rather than a style
preference: **op KINDS only, never the query string.** A filter query is the
user's own column names and cell values, and an evidence item is persisted and
sits on a path that can reach a model. `test_no_query_string_reaches_an_
evidence_item` is the executable form of that rule; the static scan in
`test_no_benchmark_vocabulary_reaches_the_model.py` cannot see runtime data.

WHAT IS NOT HERE, and it is a refusal rather than an omission: a **row-set
IDENTITY**. `n` is a cardinality and a cardinality cannot say WHICH rows. A
hash would, and `data_engine.transform_dataset` already computes one
(`outputSha256`) — but evidence `meta` is read by `antihallucination` and by
`statname` and by nothing else in `app/`, and the population check that would
have consumed an identity was measured and declined. A field with no reader is
the defect class this codebase keeps finding. See `ledgers/BUILD_WIRESTAT.md`
§4.

TWO DOMAINS, SHARING NO VOCABULARY, per the generalization gate:

  * `mycology`   — which substrate lot a flush came from against its yield,
                   with contamination as the covariate;
  * `seismology` — which sensor array a reading came from against its tremor
                   amplitude, with a dropped channel as the covariate.

Both invented here; neither noun appears anywhere in `ledgers/` or `tests/`.
Tool names are shared because the tools are the thing under test. No other
word is, and the covariate is the only structural thing the two have in
common — which is the point: same operation, different nouns.
"""
from __future__ import annotations

import json
import random

import pytest

from app.engines.agent_loop import AgentLoop
from app.engines.antihallucination import Evidence, EvidenceKind

# --- the two domains -------------------------------------------------------
DOMAINS = {
    "mycology": {
        "file": "flushes.csv",
        "feature": "substrate_lot",
        "target": "flush_yield_g",
        "control": "contaminated",
        "clock": "harvest_day",
        "objective": "Does the substrate lot change the flush yield?",
    },
    "seismology": {
        "file": "readings.csv",
        "feature": "sensor_array",
        "target": "tremor_amplitude_nm",
        "control": "channel_dropped",
        "clock": "reading_day",
        "objective": "Does the sensor array change the tremor amplitude?",
    },
}
DOMAIN_IDS = sorted(DOMAINS)


def _write(root, pid: str, domain: str, *, clock: bool = False) -> str:
    """One small frame per domain. The effect is large and the covariate real,
    so BOTH readings exist and the crude one differs from the adjusted one —
    which is the whole condition `statname` needs and the condition a run that
    only fits one model never creates."""
    d = DOMAINS[domain]
    rng = random.Random(17)
    head = [d["feature"], d["target"], d["control"]]
    if clock:
        head.insert(0, d["clock"])
    rows = [",".join(head)]
    for i in range(160):
        arm = i % 2
        # The covariate is concentrated in one arm, which is what makes the
        # adjusted estimate differ from the crude one.
        cov = 1 if (arm == 1 and i % 3 == 0) else 0
        y = 40 + 3.0 * arm - 7.0 * cov + rng.gauss(0, 2)
        row = [str(arm), f"{y:.4f}", str(cov)]
        if clock:
            row.insert(0, f"2021-{1 + i // 28:02d}-{1 + i % 28:02d}")
        rows.append(",".join(row))
    path = root / pid / "data"
    path.mkdir(parents=True, exist_ok=True)
    (path / d["file"]).write_text("\n".join(rows), encoding="utf-8")
    return f"data/{d['file']}"


class _Scripted:
    """Answers with one fixed finish. `AgentLoop` resolves a real provider for
    its window probe, so the LLM is replaced on the instance rather than mocked
    at the factory — the loop's own call goes through `self.llm.complete`."""

    def __init__(self, answer: str):
        self.answer = answer

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, **k):
        from app.engines.llm import CompletionResult

        return CompletionResult(ok=True, source="model",
                                data={"thought": "done", "tool": "finish",
                                      "answer": self.answer})


@pytest.fixture()
def fresh_store(monkeypatch):
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)


def _adjusted_evidence(domain: str, statistic: float, crude: float) -> Evidence:
    """The shape `multivariate.analyse` files through `add_test` at the
    adjusted exit, hand-built so this test owns both figures. The KEYS are the
    producer's — `statistic`, `statistic_name`, `controls`, `crude.focal.
    estimate` — because a shape retyped here could drift from the one the loop
    writes and the test would pass over a fiction."""
    d = DOMAINS[domain]
    return Evidence(
        kind=EvidenceKind.STATISTICAL_TEST,
        content=f"statistic={statistic} n=160",
        ref_id="step-4:test_hypothesis:adjusted",
        meta={"test": "multivariate", "feature": d["feature"], "target": d["target"],
              "controls": [d["control"]], "model": "ols",
              "effect_measure": "coefficient", "statistic_name": "coefficient",
              "statistic": statistic, "n": 160,
              "crude": {"focal": {"estimate": crude}}},
    )


# ===========================================================================
# ITEM 1 — THE STATISTIC-NAME CHECK IS REACHABLE
# ===========================================================================
@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_an_answer_that_calls_an_adjusted_figure_crude_is_reported(
        domain, tmp_path, monkeypatch, fresh_store):
    """THE WIRING, NOT THE MODULE. `statname.check` has always found this; what
    was never true is that a RUN called it. Driven through `run()` so the thing
    under test is the call site."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    pid = f"proj-statname-{domain}"
    _write(tmp_path, pid, domain)

    loop = AgentLoop(pid, max_steps=2, save_pipeline=False)
    loop.llm = _Scripted(
        "The mean difference is 3.91215 units, which settles the question.")
    loop.ledger.add(_adjusted_evidence(domain, 3.91215, 2.86133))

    result = loop.run(DOMAINS[domain]["objective"])

    assert len(result.statistic_names) == 1, (
        "the run filed an answer calling an adjusted coefficient a mean "
        f"difference and reported {result.statistic_names}")
    finding = result.statistic_names[0]
    assert finding["label"] == "mean difference"
    assert finding["ref"] == "step-4:test_hypothesis:adjusted"
    assert finding["crude"] == pytest.approx(2.86133)
    # The detail is written to a human and names BOTH figures and the fix.
    assert "2.86133" in finding["detail"] and "coefficient" in finding["detail"]


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_same_figure_under_its_own_name_reports_nothing(
        domain, tmp_path, monkeypatch, fresh_store):
    """A CHECK THAT FIRES ON EVERYTHING IS NOT A CHECK. Same run, same figure,
    same evidence — the only thing that moved is the noun."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    pid = f"proj-statname-ok-{domain}"
    _write(tmp_path, pid, domain)

    loop = AgentLoop(pid, max_steps=2, save_pipeline=False)
    loop.llm = _Scripted(
        "The coefficient is 3.91215 units, which settles the question.")
    loop.ledger.add(_adjusted_evidence(domain, 3.91215, 2.86133))

    assert loop.run(DOMAINS[domain]["objective"]).statistic_names == []


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_row_is_filed_at_a_door_the_gate_refused(
        domain, tmp_path, monkeypatch, fresh_store):
    """EVERY DOOR, WHICH IS THE ENTIRE REASON FOR THE PLACEMENT.

    This run does not finish: the gate refuses the answer, the run spends its
    ceiling and is filed `failed`, `completed=False`. Had the three lines gone
    into the finish branch instead of the one return, this run — the exact
    population a validity rate needs the other half of — would have filed
    nothing. Reproduced end to end on `field-t3h`, whose recorded run leaves by
    this same door."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    pid = f"proj-statname-door-{domain}"
    _write(tmp_path, pid, domain)

    loop = AgentLoop(pid, max_steps=1, save_pipeline=False)
    # The mislabel AND a figure nothing measured, so the gate blocks the answer
    # and the run spends its ceiling instead of finishing. A run whose answer
    # the gate accepts would not test the placement at all.
    loop.llm = _Scripted(
        "The mean difference is 3.91215 units, and 91.4% of the cases "
        "exceeded the registered threshold.")
    loop.ledger.add(_adjusted_evidence(domain, 3.91215, 2.86133))

    result = loop.run(DOMAINS[domain]["objective"])

    assert result.completed is False and result.stopped_reason != "finished", (
        "this fixture is meant to leave by a door the gate refused; it left by "
        f"{result.stopped_reason!r} completed={result.completed}")
    assert len(result.statistic_names) == 1, (
        "a door that is not the finish filed no statistic-name row, so a rate "
        "computed off this field would be measured over finished runs only")


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_finding_reaches_a_reader(domain, tmp_path, monkeypatch, fresh_store):
    """SERIALISED OR IT REACHES NOBODY. `app/api` answers by spreading
    `to_dict()`, and the handover patch stopped at the dataclass field — which
    would have computed this on every run and handed it to no one, the same
    defect `partial` sat in for its whole life."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    pid = f"proj-statname-reader-{domain}"
    _write(tmp_path, pid, domain)

    loop = AgentLoop(pid, max_steps=2, save_pipeline=False)
    loop.llm = _Scripted("The mean difference is 3.91215 units.")
    loop.ledger.add(_adjusted_evidence(domain, 3.91215, 2.86133))
    payload = loop.run(DOMAINS[domain]["objective"]).to_dict()

    assert "statisticNames" in payload, (
        "the field is on the object and not in the dict the API spreads")
    assert len(payload["statisticNames"]) == 1
    json.dumps(payload["statisticNames"])  # and it survives serialisation


# ===========================================================================
# ITEM 2 — THE EVIDENCE FILE SAYS WHERE ITS ROWS CAME FROM
# ===========================================================================
@pytest.mark.parametrize("domain", DOMAIN_IDS)
@pytest.mark.parametrize("shape", ["bivariate", "adjusted", "temporal"])
def test_a_test_says_which_file_it_read(
        domain, shape, tmp_path, monkeypatch, fresh_store):
    """GAP 1. Two tests over two different files were indistinguishable in the
    artifact; only `run_nodes.attrs.inputs.path` in the store had it, and the
    store is not what a checker reads.

    Every exit, because a checker that can tell two tests apart on three doors
    and not the fourth measures the door and not the class. `bivariate` reaches
    TWO exits in one call — the plain test and the adjusted reading the harness
    offers unasked — so these three shapes cover all four.
    """
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    d = DOMAINS[domain]
    pid = f"proj-src-{domain}-{shape}"
    path = _write(tmp_path, pid, domain, clock=(shape == "temporal"))
    action = {"path": path, "feature": d["feature"], "target": d["target"]}
    if shape == "adjusted":
        action["controls"] = [d["control"]]

    loop = AgentLoop(pid, max_steps=3, save_pipeline=False)
    observation, ok, err = loop._dispatch("test_hypothesis", action, step_index=4)
    assert ok, f"the fixture did not run the test: {err} / {observation[:200]}"
    if shape == "temporal":
        assert "TEST: timeseries" in observation, (
            "this fixture is meant to reach the temporal exit and reached "
            f"{observation.splitlines()[0]!r}")

    tests = [e for e in loop.ledger.items
             if e.kind is EvidenceKind.STATISTICAL_TEST]
    assert tests, "no statistical_test evidence was filed at all"
    for e in tests:
        assert (e.meta or {}).get("source_path") == path, (
            f"{e.ref_id} recorded n and its columns and not which file it "
            f"read: {e.meta}")


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_a_filter_and_a_derive_are_no_longer_the_same_artifact_row(
        domain, tmp_path, monkeypatch, fresh_store):
    """GAP 2. `meta` was `{columns, derivedFrom}` for both, so an op that
    removed 40% of the rows and an op that added a column were one row in the
    evidence file. A ROADMAP entry claimed every `transform_data` records its
    ops; that is true of the STORE and was false here."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    d = DOMAINS[domain]
    pid = f"proj-ops-{domain}"
    path = _write(tmp_path, pid, domain)

    def transform(ops, out_name):
        loop = AgentLoop(pid, max_steps=3, save_pipeline=False)
        observation, ok, err = loop._dispatch(
            "transform_data",
            {"path": path, "ops": ops, "output_path": f"data/{out_name}"},
            step_index=2)
        assert ok, f"{err}: {observation[:300]}"
        items = [e for e in loop.ledger.items if e.ref_id == "step-2:transform_data"]
        assert len(items) == 1
        return items[0].meta

    filtered = transform([{"op": "filter", "query": f"{d['control']} == 0"}],
                         "kept.csv")
    derived = transform(
        [{"op": "derive", "name": "doubled", "expression": f"{d['target']} * 2"}],
        "wider.csv")

    assert filtered["ops"] == ["filter"] and derived["ops"] == ["derive"]
    assert filtered["rowsOut"] < filtered["rowsIn"], (
        "the fixture's filter was meant to remove rows")
    assert derived["rowsOut"] == derived["rowsIn"], (
        "a derive adds a column and must not change the row count")
    assert filtered != derived, (
        "the two transforms still record the same thing")


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_no_query_string_reaches_an_evidence_item(
        domain, tmp_path, monkeypatch, fresh_store):
    """THE GATE 1 CONSTRAINT, EXECUTABLE.

    `test_no_benchmark_vocabulary_reaches_the_model.py` scans SOURCE and cannot
    see a runtime value. A filter query is the user's own column names and cell
    values, and evidence `meta` is persisted to `evidence.labrynn` and sits on
    a path that can reach a model. The op KIND is a closed vocabulary of verbs
    the harness owns; `detail` and the raw args beside it in the op log are not
    and are not taken.
    """
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    d = DOMAINS[domain]
    pid = f"proj-gate1-{domain}"
    path = _write(tmp_path, pid, domain)
    # A value that could only have come from the query.
    query = f"{d['control']} == 0 and {d['target']} > 41.5"

    loop = AgentLoop(pid, max_steps=3, save_pipeline=False)
    observation, ok, err = loop._dispatch(
        "transform_data",
        {"path": path, "ops": [{"op": "filter", "query": query}],
         "output_path": "data/screened.csv"},
        step_index=2)
    assert ok, f"{err}: {observation[:300]}"

    metas = json.dumps([e.meta for e in loop.ledger.items], default=str)
    assert query not in metas, "the filter query was written into an evidence item"
    assert "41.5" not in metas, (
        "a literal from the filter expression reached an evidence item")
    assert "filter" in metas, "the op kind was dropped along with the query"


@pytest.mark.parametrize("domain", DOMAIN_IDS)
def test_the_new_meta_keys_contribute_nothing_to_the_grounding_pools(
        domain, tmp_path, monkeypatch, fresh_store):
    """THE GROUNDING POOLS DO NOT MOVE — DIFFERENTIALLY, not by inspection.

    `_measured_scalars` walks every non-underscore meta value on a
    STATISTICAL_TEST and admits anything `float()` accepts, so any new meta key
    is a candidate operand for the derivation search. Asserting that a
    particular NUMBER is absent from the pool proves nothing: `rowsIn` is 160
    and so is the test's `n`, and the first version of this test passed the
    coincidence off as the invariant.

    So the pools are computed twice over the SAME recorded items — once as the
    loop filed them, once with this round's four keys stripped — and compared.
    Equality is the actual claim: the keys are bookkeeping about WHERE, and a
    reader of the gate cannot tell they exist.

    `rowsIn`/`rowsOut` are integers and WOULD be admitted on a
    STATISTICAL_TEST; they are on a DATASET_PROFILE, where `_measured_scalars`
    reads `rowCount` and nothing else. That is why they are not spelled
    `rowCount`.
    """
    from dataclasses import replace

    from app.config import settings
    from app.engines.antihallucination import EvidenceLedger

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    d = DOMAINS[domain]
    pid = f"proj-pool-{domain}"
    path = _write(tmp_path, pid, domain)

    loop = AgentLoop(pid, max_steps=3, save_pipeline=False)
    loop._dispatch("test_hypothesis",
                   {"path": path, "feature": d["feature"], "target": d["target"],
                    "controls": [d["control"]]}, step_index=4)
    loop._dispatch("transform_data",
                   {"path": path,
                    "ops": [{"op": "filter", "query": f"{d['control']} == 0"}],
                    "output_path": "data/kept.csv"}, step_index=5)

    added = {"source_path", "rowsIn", "rowsOut", "ops"}
    assert any(added & set(e.meta or {}) for e in loop.ledger.items), (
        "the fixture recorded none of the new keys, so this proves nothing")

    without = EvidenceLedger([
        replace(e, meta={k: v for k, v in (e.meta or {}).items() if k not in added})
        for e in loop.ledger.items])

    assert sorted(loop.ledger.measured_numbers()) == sorted(without.measured_numbers())
    assert sorted(loop.ledger.numbers()) == sorted(without.numbers())
    assert loop.ledger.grounding_text() == without.grounding_text()
    assert loop.ledger.known_columns() == without.known_columns()
    assert loop.ledger.measured_column_sets() == without.measured_column_sets()
