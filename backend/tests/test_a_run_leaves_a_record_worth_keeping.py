"""What survives a benchmark run, once the raw artifact is deleted.

NOT A `qa_reports/` DIRECTORY OF PROSE. A finding that matters from a run is a
defect, and a defect's durable form here is a TEST -- every fix in this pass
carries one whose docstring records the measured run and its numbers. A second
place lessons live drifts from the tests the moment either changes, which is the
defect this effort keeps meeting.

So this stores what a test cannot: the SHAPE of a run, comparable across runs.
The clearest signal in this effort's failures was never in an observation -- it
was that `teachingratings` spent most of its steps on one tool and `boxes` spent
most of them failing. Neither is visible in a pass/fail column.

Every test calls the code. None reads source text.
"""
import json

import pytest

from scripts.benchmarks import qa_report


def _write(tmp_path, name, **run):
    p = tmp_path / name
    p.write_text(json.dumps(run), encoding="utf-8")
    return p


def test_the_flailing_run_is_visible_in_two_numbers(tmp_path):
    """MEASURED, BLADE `teachingratings`: 11 of 12 steps failed and 8 of them
    were one tool. A pass/fail column says "partial" and nothing else."""
    p = _write(tmp_path, "blade_teachingratings_run.json",
               status="partial", stopped="max_steps_partial",
               answer="PARTIAL RESULT - no conclusion",
               steps=[{"tool": "reproduce", "ok": False} for _ in range(8)]
                     + [{"tool": "list_files", "ok": False} for _ in range(3)]
                     + [{"tool": "profile_dataset", "ok": True}])
    row = qa_report.summarise(p)
    assert row["failureDensity"] > 0.9
    assert row["toolMonoculture"] > 0.6
    assert row["busiestTool"] == "reproduce"


def test_a_healthy_run_reads_as_healthy(tmp_path):
    p = _write(tmp_path, "blade_reading_run.json",
               status="complete", stopped="finished", answer="The effect is 0.13.",
               steps=[{"tool": "profile_dataset", "ok": True},
                      {"tool": "test_hypothesis", "ok": True}])
    row = qa_report.summarise(p)
    assert row["runHealth"] is True and row["answerCertified"] is True
    assert row["failureDensity"] == 0.0


def test_the_health_verdict_is_the_products(tmp_path):
    """A private copy here would be the defect `grade.py`'s header describes: a
    report that manufactures the belief that the system works."""
    from app.engines.agent_loop import LoopResult

    for status, stopped, answer in (
        ("complete", "finished", "NL"),
        ("partial", "budget_partial", "Not Applicable"),
        ("complete", "finished", ""),
    ):
        p = _write(tmp_path, f"x_{stopped}_{len(answer)}_run.json",
                   status=status, stopped=stopped, answer=answer, steps=[])
        assert (qa_report.summarise(p)["runHealth"]
                is LoopResult(answer=answer, stopped_reason=stopped).health()["run_health"])


def test_nothing_bulky_is_kept(tmp_path):
    """Observations and answers are the bulk, they are what `.gitignore`
    already excludes, and neither is comparable between two tasks."""
    p = _write(tmp_path, "big_run.json", status="complete", stopped="finished",
               answer="A" * 5000,
               steps=[{"tool": "read_file", "ok": True,
                       "observation": "B" * 20000, "args": {"path": "secret.csv"}}])
    blob = json.dumps(qa_report.summarise(p))
    assert "B" * 100 not in blob, "an observation was carried into the record"
    assert "A" * 100 not in blob, "the answer text was carried into the record"
    assert "secret.csv" not in blob, "step arguments were carried into the record"
    assert len(blob) < 1200, f"the record is {len(blob)} bytes; it must stay small"


def test_a_run_with_no_steps_does_not_divide_by_zero(tmp_path):
    p = _write(tmp_path, "empty_run.json", status="failed", stopped="no_model",
               answer="", steps=[])
    row = qa_report.summarise(p)
    assert row["failureDensity"] == 0.0 and row["toolMonoculture"] == 0.0


def test_the_log_is_append_only(tmp_path, monkeypatch):
    """A run that happened is a fact. Rewriting the log to make a later run look
    better is the one thing a QA record must not allow."""
    monkeypatch.setattr(qa_report, "LOG", tmp_path / "log.jsonl")
    p = _write(tmp_path, "a_run.json", status="complete", stopped="finished",
               answer="x", steps=[{"tool": "t", "ok": True}])
    qa_report.record(p)
    qa_report.record(p)
    assert len(qa_report._rows()) == 2
