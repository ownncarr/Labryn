r"""A script's output is only citable if the run is told where it went.

THE ASYMMETRY. `sandbox.py` starts the child with `cwd = the workspace ROOT`,
so a script doing `to_csv('derived_fees.csv')` writes BESIDE `data/`. Every
input the run was handed lives INSIDE `data/`. Nothing reported the difference:
the run_python observation is the script's own stdout, and
`ExecutionResult.artifacts` lists `plots/*.png` and nothing else.

MEASURED, DABstep 2581 (status=complete, 601,784 tokens, 30 calls):

    step  9  inspect_rows     FAILED  dataset path does not exist
    step 10  transform_data   FAILED  dataset path does not exist
    step 12  profile_dataset  FAILED  dataset path does not exist
    step 16  inspect_rows     ok      ...\verify-dab-2581\derived_fees.csv

Three steps spent guessing `data/derived_fees.csv`, for a fact the harness held
in `_note_model_writes` the entire time. This is the defect `transform_data`
closed with `readBackAs`, on the run_python lane.

Every test here drives the REAL loop — the sandbox actually runs, the file
actually lands, and the string asserted on is the one that reached the scripted
model's next prompt. The helper in `test_file_laundering.py` re-implements the
loop's wrapper around `_execute` and would prove nothing about wiring.
"""
import pytest

from app.engines.agent_loop import AgentLoop

PID = "proj-where-it-landed"


class _ScriptedLLM:
    def __init__(self, actions):
        self._actions = list(actions)
        self.prompts: list[str] = []

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        self.prompts.append("\n".join(list(prompt.stable) + list(prompt.volatile)))
        if not self._actions:
            return CompletionResult(ok=False, source="unavailable", reason="script exhausted")
        return CompletionResult(ok=True, source="model", data=self._actions.pop(0))


@pytest.fixture()
def project(temp_workspace):
    data = temp_workspace / PID / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "payments.csv").write_text("merchant,fee\na,1.0\nb,2.0\n", encoding="utf-8")
    return temp_workspace / PID


def _run(monkeypatch, actions):
    llm = _ScriptedLLM(actions)
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", llm)
    loop = AgentLoop(PID, max_steps=4, save_pipeline=False, dataset_path="data/payments.csv")
    result = loop.run("which merchant pays the most?", "data/payments.csv")
    return loop, llm, result


#: The script from the trace, reduced: reads an input under `data/`, writes its
#: output with a bare relative name. `csv` rather than pandas so the subprocess
#: is cheap.
WRITES_AT_THE_ROOT = {
    "thought": "derive the fees",
    "tool": "run_python",
    "code": (
        "import csv\n"
        "rows = list(csv.DictReader(open('data/payments.csv')))\n"
        "with open('derived_fees.csv', 'w', newline='') as f:\n"
        "    w = csv.writer(f)\n"
        "    w.writerow(['merchant', 'fee'])\n"
        "    w.writerows([[r['merchant'], r['fee']] for r in rows])\n"
        "print('derived', len(rows), 'rows')\n"
    ),
}

_FINISH = {"thought": "done", "tool": "finish", "answer": "b pays the most."}


# ======================================================================
# THE ASYMMETRY IS REAL
# ======================================================================
def test_a_bare_filename_lands_at_the_root_not_under_data(project, monkeypatch):
    """NON-VACUITY for everything below. If the sandbox ever starts in `data/`
    this file is testing nothing, and `data/payments.csv` would stop resolving
    — which is the read pattern in every existing trace."""
    _run(monkeypatch, [WRITES_AT_THE_ROOT, _FINISH])

    assert (project / "derived_fees.csv").is_file(), "the script did not write at all"
    assert not (project / "data" / "derived_fees.csv").exists()


# ======================================================================
# THE FIX — the run is TOLD, in the spelling the tools take
# ======================================================================
def test_the_next_prompt_names_the_file_the_script_wrote(project, monkeypatch):
    _loop, llm, _r = _run(monkeypatch, [WRITES_AT_THE_ROOT, _FINISH])

    after = next((p for p in llm.prompts if "FILES THIS SCRIPT WROTE" in p), "")
    assert after, "the run was never told the script wrote anything"
    assert "'derived_fees.csv'" in after
    # THE WHOLE POINT: the spelling offered is the one that RESOLVES. Offering
    # `data/derived_fees.csv` here would reproduce the three lost steps.
    assert "'data/derived_fees.csv'" not in after


def test_the_named_path_actually_resolves(project, monkeypatch):
    """The note is only worth sending if a later step can pass the string back
    verbatim. Resolved through the real resolver, not eyeballed."""
    from app.engines import workspace_tools as wt

    _loop, _llm, result = _run(monkeypatch, [WRITES_AT_THE_ROOT, _FINISH])

    step = next(s for s in result.steps if s.tool == "run_python")
    produced = [p for p in step.produced if p.endswith("derived_fees.csv")]
    assert produced, f"step.produced did not name the output: {step.produced}"
    assert wt.resolve_in_project(PID, produced[0]).is_file()


def test_a_script_that_writes_nothing_says_nothing(project, monkeypatch):
    """A note on every step is noise, and noise is what the model learns to
    skip. Only a step that PRODUCED something reports."""
    _loop, llm, _r = _run(monkeypatch, [
        {"thought": "just look", "tool": "run_python",
         "code": "import csv\nprint(len(list(csv.DictReader(open('data/payments.csv')))))\n"},
        _FINISH,
    ])
    assert not any("FILES THIS SCRIPT WROTE" in p for p in llm.prompts)


def test_a_failing_script_still_reports_what_it_managed_to_write(project, monkeypatch):
    """Half a pipeline leaves half a file, and the next step needs to know it is
    there — a crash is exactly when the run is most likely to re-derive it."""
    _loop, llm, _r = _run(monkeypatch, [
        {"thought": "write then die", "tool": "run_python",
         "code": ("open('partial.csv', 'w').write('merchant,fee' + chr(10))\n"
                  "raise SystemExit(1)\n")},
        _FINISH,
    ])
    after = next((p for p in llm.prompts if "FILES THIS SCRIPT WROTE" in p), "")
    assert "'partial.csv'" in after


# ======================================================================
# CONTAINMENT IS NOT RELAXED
# ======================================================================
def test_nothing_outside_the_workspace_is_ever_reported_as_relative(
    project, monkeypatch, tmp_path,
):
    """The note is built from `_workspace_snapshot`, which rglobs the project
    root — so an escape cannot be laundered into a workspace-relative name that
    a later tool would then resolve to an INNOCENT in-workspace file.

    The sandbox is containment-by-convention, not an OS boundary (its own
    module docstring says so), so this asserts the reporting half only: what
    escapes stays invisible here rather than coming back wearing a local name.
    """
    outside = tmp_path / "escaped.csv"
    _loop, llm, _r = _run(monkeypatch, [
        {"thought": "escape", "tool": "run_python",
         "code": "open(%r, 'w').write('x')%sprint('done')" % (str(outside), chr(10))},
        _FINISH,
    ])
    assert not any("escaped.csv" in p for p in llm.prompts)
    assert not (project / "escaped.csv").exists()
    if outside.exists():
        outside.unlink()
