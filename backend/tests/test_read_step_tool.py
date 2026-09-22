"""A persisted observation is fetchable by ref.

Distillation deliberately emits an index, not the hidden middle of an
observation. That only helps a small model if the ref is actionable. `read_file`
accepts a `step-8:inspect_rows` path and turns it back into the bytes the
harness already persisted, without re-running the original tool or adding a new
tool to the preamble.
"""

from app.engines import agent_loop as al


def test_step_refs_do_not_cost_a_new_tool_or_schema_property():
    assert "read_step" not in al.ACTION_SCHEMA["properties"]["tool"]["enum"]
    assert "read_step" not in al.REQUIRED_ARGS
    assert "ref" not in al.ACTION_SCHEMA["properties"]


def test_read_file_resolves_the_persisted_observation(monkeypatch, temp_workspace):
    ref = "step-8:inspect_rows"
    monkeypatch.setattr(al.distill, "resolve", lambda run_id, asked: (
        "fee\nA,12.5\nB,9.0" if asked == ref else None
    ))
    loop = al.AgentLoop("proj-read-step", save_pipeline=False)
    loop.run_id = "run-read-step"

    observation, ok, error_class = loop._execute("read_file", {"path": ref}, 0)

    assert ok is True
    assert error_class is None
    assert f"OBSERVATION {ref}" in observation
    assert "fee\nA,12.5" in observation
    assert f"cite {ref}" in observation


def test_read_file_refuses_an_unknown_step_ref(monkeypatch, temp_workspace):
    monkeypatch.setattr(al.distill, "resolve", lambda run_id, ref: None)
    loop = al.AgentLoop("proj-read-step-missing", save_pipeline=False)
    loop.run_id = "run-read-step-missing"

    observation, ok, error_class = loop._execute(
        "read_file", {"path": "step-99:nope"}, 0)

    assert ok is False
    assert error_class == "InvalidArguments"
    assert "could not resolve" in observation


def test_normal_read_file_still_requires_a_path(temp_workspace):
    loop = al.AgentLoop("proj-read-step-empty", save_pipeline=False)

    observation, ok, error_class = loop._execute("read_file", {}, 0)

    assert ok is False
    assert error_class
