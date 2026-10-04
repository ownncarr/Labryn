"""Absence established by local inspection is a finding, not a failed run.

The field defect was not benchmark-specific: a run could inspect the workspace,
correctly say a requested file/column was absent, and still be filed as failed
because only dataset/statistical tools counted as grounding. A local inventory is
harness-measured evidence about what files are present.
"""

from __future__ import annotations

from app.engines.agent_loop import AgentLoop, LoopResult
from app.engines.antihallucination import (
    AntiHallucinationEngine,
    Evidence,
    EvidenceKind,
    VERIFIED_KEYS_FIELD,
)
from app.engines.verification_engine import (
    cross_check_grouped_aggregate,
    cross_check_scalar_aggregate,
)
from app.engines.workspace_tools import read_file


def test_list_files_enters_the_ledger_as_inventory_evidence(temp_workspace):
    project = "absence-inventory"
    root = temp_workspace / project / "data"
    root.mkdir(parents=True)
    (root / "cycles.csv").write_text("program,count\nheavy,3\n", encoding="utf-8")

    loop = AgentLoop(project, run_id="loop-absence-inventory", save_pipeline=False)
    observation, ok, error = loop._dispatch(
        "list_files", {"pattern": "data/cycles_2024.csv"}, step_index=1
    )

    assert ok is True
    assert error is None
    assert "matchedNothing" in observation
    assert loop.ledger.has_grounding
    item = loop.ledger.items[-1]
    assert item.kind is EvidenceKind.WORKSPACE_INVENTORY
    assert item.ref_id == "step-1:list_files"
    assert item.meta["matchedNothing"] is True
    assert item.meta["projectFileCount"] == 1


def test_a_grounded_absence_is_complete_even_without_the_schema_flag(temp_workspace):
    project = "absence-finding"
    (temp_workspace / project).mkdir(parents=True)
    loop = AgentLoop(project, run_id="loop-absence-finding", save_pipeline=False)
    loop.ledger.add(
        Evidence(
            EvidenceKind.WORKSPACE_INVENTORY,
            "pattern=data/cycles_2024.csv file=data/cycles.csv "
            "matchedNothing=true projectFileCount=1",
            "step-1:list_files",
        )
    )

    answer = "File data/cycles_2024.csv not found in the workspace."
    gate = AntiHallucinationEngine.check(answer, loop.ledger)

    assert loop._grounded_absence_answer(answer, gate)


def test_unanswerable_status_and_completed_agree():
    result = LoopResult(answer="The requested field is not in the profiled file.")
    result.stopped_reason = "unanswerable"

    assert result.run_status == "complete"
    assert result.completed is True


def test_missing_file_error_names_close_workspace_match(temp_workspace):
    project = "nearby-file"
    root = temp_workspace / project / "data"
    root.mkdir(parents=True)
    (root / "cycles.csv").write_text("program,cycles\nheavy,15\n", encoding="utf-8")

    try:
        read_file(project, "data/cycles_2024.csv")
    except FileNotFoundError as exc:
        message = str(exc)
    else:  # pragma: no cover - the assertion below is clearer than pytest.raises here.
        raise AssertionError("read_file should fail when the exact path is absent")

    assert "data/cycles_2024.csv does not exist" in message
    assert "closest existing file(s): data/cycles.csv" in message


def test_filtered_scalar_aggregate_is_rederived_from_rows(tmp_path):
    source = tmp_path / "cycles.csv"
    source.write_text(
        "program,cycles\nheavy,10\nlight,4\nheavy,5\n",
        encoding="utf-8",
    )
    block = {
        "measure": "sum",
        "of": "cycles",
        "within_by": "program",
        "within": "heavy",
        "value": 15,
    }

    verdict = cross_check_scalar_aggregate(block, str(source))

    assert verdict["agrees"] is True
    assert verdict["n_used"] == 2
    assert block[VERIFIED_KEYS_FIELD] == ["value", "measure", "of", "within", "within_by"]


def test_grouped_percentage_rounding_at_half_unit_is_not_refused(tmp_path):
    source = tmp_path / "rates.csv"
    source.write_text(
        "segment,year,failure_rate\n"
        "control,2021,0.13955\n",
        encoding="utf-8",
    )
    blocks = [{
        "measure": "rate",
        "of": "failure_rate",
        "by": "segment",
        "group": "control",
        "series_by": "year",
        "series": "2021",
        "value": 13.96,
        "unit": "%",
        "n": 1,
    }]

    verdict = cross_check_grouped_aggregate(blocks, str(source))

    assert verdict["agrees"] is True
    assert "value" in blocks[0][VERIFIED_KEYS_FIELD]
