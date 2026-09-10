"""`search_files` — the content half of `list_files`.

Before this, matching a file NAME was a tool and matching its CONTENTS was not,
so "which of these files has a churn column" was answered by read_file'ing the
directory until the context budget ran out.
"""

import json

import pytest

from app.engines import workspace_tools as wt
from app.engines.agent_loop import ACTION_SCHEMA


@pytest.fixture()
def ws(tmp_path, monkeypatch):
    monkeypatch.setattr(wt.settings, "WORKSPACE_ROOT", tmp_path)
    pid = "searchproj"
    wt.write_file(pid, "sales.csv", "region,amount\nnorth,10\nsouth,20\n")
    wt.write_file(pid, "users.csv", "user_id,churned,plan_tier\n1,0,pro\n2,1,free\n")
    wt.write_file(pid, "notes.md", "We should model CHURNED against plan tier.\n")
    return pid


def test_it_finds_the_one_file_holding_the_column(ws):
    out = wt.search_files(ws, "churned", glob="*.csv")
    assert {m["path"] for m in out["matches"]} == {"users.csv"}
    assert out["matches"][0]["line"] == 1


def test_it_is_case_insensitive_by_default(ws):
    """A column is 'churned' and the prose says 'CHURNED'; both are the answer."""
    out = wt.search_files(ws, "churned")
    assert {m["path"] for m in out["matches"]} == {"users.csv", "notes.md"}


def test_case_sensitive_when_asked(ws):
    out = wt.search_files(ws, "CHURNED", case_sensitive=True)
    assert {m["path"] for m in out["matches"]} == {"notes.md"}


def test_a_miss_is_reported_as_a_miss(ws):
    out = wt.search_files(ws, "revenue_forecast")
    assert out["match_count"] == 0
    assert out["files_scanned"] >= 3


def test_unscanned_is_not_reported_as_absent(ws, tmp_path):
    """A binary file is SKIPPED, not searched — and the result must say so.

    Reporting 'no matches' for a file nothing opened is the same lie as
    'verified blank' for a scan nothing read.
    """
    (wt.project_root(ws) / "model.pkl").write_bytes(b"\x80\x04churned")
    out = wt.search_files(ws, "churned")
    assert out["files_skipped_not_text"] >= 1
    assert "model.pkl" not in {m["path"] for m in out["matches"]}


def test_a_bad_regex_is_an_answer_not_a_crash(ws):
    with pytest.raises(wt.WorkspacePathError):
        wt.search_files(ws, "unclosed(")


def test_results_are_bounded(ws):
    wt.write_file(ws, "big.txt", "churned\n" * 5000)
    out = wt.search_files(ws, "churned", max_matches=10)
    assert len(out["matches"]) == 10
    assert out["hit_limit"] is True


def test_it_cannot_read_outside_the_workspace(ws, tmp_path):
    """rglob is anchored to project_root; a sibling project must stay invisible."""
    wt.write_file("otherproj", "secret.txt", "churned by the other tenant")
    out = wt.search_files(ws, "other tenant")
    assert out["match_count"] == 0


def test_the_tool_is_reachable_from_the_action_schema():
    assert "search_files" in ACTION_SCHEMA["properties"]["tool"]["enum"]
    assert "regex" in ACTION_SCHEMA["properties"]
