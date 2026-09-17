"""A column this run created is a column this run may name.

MEASURED, alpha task 05A on the clean sweep: SEVENTEEN blocking verdicts, every
one of them

    no column named 'hosp_per_100k' exists in the attached dataset

about columns `derive` had just produced and `inspect_rows` had just read back.
The run was filed UNCERTIFIED for citing its own work.

`EvidenceLedger.known_columns()` was fed by `add_profile` and by nothing else,
so the entity universe was frozen at the shape of the ORIGINAL file. That
defeats the whole point of a grounding transform: naming the column you derived
is the only way to report it, and the gate refused the name.
"""
import pandas as pd
import pytest

from app.engines.agent_loop import AgentLoop
from app.engines.antihallucination import AntiHallucinationEngine


@pytest.fixture()
def loop(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    pid = "proj-derived"
    (tmp_path / pid / "data").mkdir(parents=True, exist_ok=True)
    pd.DataFrame({
        "region": ["R00", "R01", "R02"],
        "cases_reported": [97, 42, 310],
        "population": [917_300, 111_000, 2_100_000],
    }).to_csv(tmp_path / pid / "data" / "s.csv", index=False)
    return AgentLoop(pid, dataset_path="data/s.csv")


def _derive(loop, name="cases_per_100k", out="rates.csv"):
    return loop._execute("transform_data", {
        "tool": "transform_data", "path": "data/s.csv",
        "ops": [{"op": "derive", "name": name,
                 "expression": "cases_reported / population * 100000"}],
        "output_path": out,
    }, 3)


# ----------------------------------------------------------------------
def test_a_derived_column_enters_the_entity_universe(loop):
    _msg, ok, _err = _derive(loop)
    assert ok
    assert "cases_per_100k" in loop.ledger.known_columns()


def test_an_omitted_output_path_stays_beside_the_input_file(loop):
    """The loop must not move default transform output out of `data/`.

    `data_engine` defaults beside the source file. The agent loop overrode that
    by always passing the workspace root as `output_root`, so a default write
    landed at `s__transformed.csv` while later tools naturally looked under
    `data/`.
    """
    msg, ok, _err = loop._execute("transform_data", {
        "tool": "transform_data",
        "path": "data/s.csv",
        "ops": [{"op": "derive", "name": "cases_per_100k",
                 "expression": "cases_reported / population * 100000"}],
    }, 3)

    assert ok, msg
    assert "readBackAs: data/s__transformed.csv" in msg


def test_the_original_columns_survive_the_transform(loop):
    """The derived file's column list must ADD to the universe, not replace it:
    a later sentence still names the source columns."""
    _derive(loop)
    known = loop.ledger.known_columns()
    for original in ("region", "cases_reported", "population"):
        assert original in known


def test_naming_a_derived_column_is_no_longer_blocked(loop):
    """THE REGRESSION TEST. This is the sentence 05A could not get past."""
    _derive(loop)
    gate = AntiHallucinationEngine.check(
        "The `cases_per_100k` column was computed from `cases_reported`.",
        loop.ledger)
    entity_blocks = [v for v in gate.verdicts
                     if v.blocks and v.claim.kind.value == "entity"]
    assert not entity_blocks, (
        f"the run cannot cite its own derived column: "
        f"{[v.claim.text for v in entity_blocks]}"
    )


def test_an_invented_column_is_still_refused(loop):
    """NON-VACUITY. If the transform added every name it saw, the gate would
    stop catching the thing it exists for.

    Backticked, because that is what makes it an ENTITY claim at all — a bare
    identifier in prose is not read as one, and a test that omitted the
    backticks was asserting over zero claims.
    """
    _derive(loop)
    gate = AntiHallucinationEngine.check(
        "The `hospitalisations_per_bed` column shows the strain.", loop.ledger)
    entity_blocks = [v for v in gate.verdicts
                     if v.blocks and v.claim.kind.value == "entity"]
    assert entity_blocks, "a column nothing produced must still be refused"


def test_the_evidence_names_the_file_it_describes(loop):
    """Two derived files in one run must not be indistinguishable in the
    ledger — a reader tracing a figure needs to know which file it came from."""
    _derive(loop, name="cases_per_100k", out="a.csv")
    _derive(loop, name="rate_b", out="b.csv")
    known = loop.ledger.known_columns()
    assert {"cases_per_100k", "rate_b"} <= known
    contents = " ".join(e.content for e in loop.ledger._items)
    assert "a.csv" in contents and "b.csv" in contents


def test_a_failed_transform_adds_nothing(loop):
    """A refused op must not put its intended column name into the universe —
    that would let the run cite a column it never managed to create."""
    _msg, ok, _err = loop._execute("transform_data", {
        "tool": "transform_data", "path": "data/s.csv",
        "ops": [{"op": "derive", "name": "ghost", "expression": "nonexistent / 2"}],
        "output_path": "g.csv",
    }, 4)
    assert ok is False
    assert "ghost" not in loop.ledger.known_columns()


# ----------------------------------------------------------------------
# THE OTHER HALF. A column READ BACK is a column that exists.
# ----------------------------------------------------------------------
# MEASURED, alpha 08A: six blocking verdicts, all "no column named 'otif_drop'
# exists in the attached dataset", on a column step 26 had just read out of a
# real file with `inspect_rows`. The run had built it with `run_python` instead
# of `transform_data`, so nothing registered it.
#
# The module docstring above names `inspect_rows` as half of the original 05A
# measurement and only the WRITING half was wired up. The rule is about the
# file, not the tool that made it.
def test_inspect_rows_teaches_the_columns_it_read(loop, tmp_path):
    pid = "proj-derived"
    pd.DataFrame({"region": ["R00"], "otif_drop": [0.12]}).to_csv(
        tmp_path / pid / "data" / "built_elsewhere.csv", index=False)

    _msg, ok, _err = loop._execute(
        "inspect_rows", {"tool": "inspect_rows", "path": "data/built_elsewhere.csv"}, 9)
    assert ok
    assert "otif_drop" in loop.ledger.known_columns()


def test_a_column_read_back_can_be_named_in_the_answer(loop, tmp_path):
    """THE REGRESSION TEST — the sentence 08A could not get past."""
    pid = "proj-derived"
    pd.DataFrame({"region": ["R00"], "otif_drop": [0.12]}).to_csv(
        tmp_path / pid / "data" / "built_elsewhere.csv", index=False)
    loop._execute("inspect_rows", {"tool": "inspect_rows", "path": "data/built_elsewhere.csv"}, 9)

    gate = AntiHallucinationEngine.check(
        "The `otif_drop` column is largest for R00.", loop.ledger)
    blocks = [v for v in gate.verdicts if v.blocks and v.claim.kind.value == "entity"]
    assert not blocks, [v.claim.text for v in blocks]


def test_inspect_rows_reports_the_whole_file_not_the_subset(loop, tmp_path):
    """`columns=` NARROWS the frame. Registering post-narrowing would teach the
    universe only what was asked for, and a later sentence naming a sibling
    column would be refused for a file that contains it."""
    pid = "proj-derived"
    pd.DataFrame({"region": ["R00"], "otif_drop": [0.12], "lane": ["L1"]}).to_csv(
        tmp_path / pid / "data" / "wide.csv", index=False)
    loop._execute("inspect_rows", {
        "tool": "inspect_rows", "path": "data/wide.csv", "columns": ["region"]}, 9)
    known = loop.ledger.known_columns()
    assert {"region", "otif_drop", "lane"} <= known


def test_a_failed_read_teaches_nothing(loop):
    """NON-VACUITY: a file that is not there must not populate the universe."""
    _msg, ok, _err = loop._execute(
        "inspect_rows", {"tool": "inspect_rows", "path": "data/missing.csv"}, 9)
    assert ok is False
    assert "otif_drop" not in loop.ledger.known_columns()
