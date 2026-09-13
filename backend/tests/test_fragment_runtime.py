"""Fragments that cannot run alone, replayed by a runtime that can run them.

`pipeline_fragments` has decomposed scripts into non-self-sufficient stages
since it was written, and NOTHING CALLED IT — because a decomposition nobody
can replay is one nobody can afford to store. So pipelines kept the whole
script in a `code` column: a self-sufficient program one SELECT away from
running anywhere, which is the thing the module exists to prevent.

Two gaps had to close before a runtime was possible, and both were found by
trying to write one:

    the ALIAS   `needs` recorded "pandas" and the name the source binds it to
                (`pd`) was computed, used to scope `requires`, and discarded.
                A runtime would have had to ASSUME the conventional alias.
    the CHECK   nothing re-validated `needs` at execution time, where a
                declared need becomes a real import.

The property under test is the one the product claims: what is STORED cannot
run, and what RUNS is built at execution time and never written down.
"""
import pathlib
import tempfile

import pandas as pd
import pytest

from app.engines import fragment_runtime as fr
from app.engines.pipeline_fragments import Fragment, decompose, is_self_sufficient

SCRIPT = """import pandas as pd
import numpy as np
df = pd.read_csv(DATASET_PATH)
r = np.corrcoef(df['support_tickets'], df['churned'])[0, 1]
n = len(df)
print(f"corr={r:.4f} n={n}")
"""


@pytest.fixture
def workspace(monkeypatch):
    from app.config import settings

    root = pathlib.Path(tempfile.mkdtemp())
    monkeypatch.setattr(settings, "WORKSPACE_ROOT", root)
    project = root / "p"
    (project / "data").mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"support_tickets": [1, 2, 3, 4, 5],
                  "churned": [0, 0, 1, 1, 1]}).to_csv(
        project / "data" / "c.csv", index=False)
    return project


# ----------------------------------------------------------------------
# THE PROPERTY THE PRODUCT CLAIMS
# ----------------------------------------------------------------------
def test_the_script_runs_anywhere_and_its_fragments_do_not():
    """The before and after, in one assertion each. If the first ever goes
    False this test is measuring nothing."""
    assert is_self_sufficient(SCRIPT), "the fixture is no longer a runnable program"
    assert not any(is_self_sufficient(f.source) for f in decompose(SCRIPT))


def test_no_fragment_carries_an_import():
    assert all("import" not in f.source for f in decompose(SCRIPT))


def test_the_fragments_still_replay_to_the_right_answer(workspace):
    """NON-VACUITY, and the reason the moat is affordable: storing something
    unrunnable is only acceptable if the product can still run it."""
    from app.engines.sandbox import ExecutionSandbox

    out = fr.run(
        decompose(SCRIPT),
        sandbox=ExecutionSandbox(workspace_path=workspace),
        dataset_path=str(workspace / "data" / "c.csv"),
    )
    assert out.ok, out.error
    assert "corr=0.8660" in out.stdout
    assert "n=5" in out.stdout


def test_the_composed_program_is_not_part_of_the_result(workspace):
    """It exists for one subprocess and is never handed back. A `FragmentRun`
    carrying the composed source would put a runnable program wherever the
    result is logged."""
    from app.engines.sandbox import ExecutionSandbox

    out = fr.run(
        decompose(SCRIPT),
        sandbox=ExecutionSandbox(workspace_path=workspace),
        dataset_path=str(workspace / "data" / "c.csv"),
    )
    payload = out.to_dict()
    assert "source" not in payload
    assert "import" not in str(payload)


# ----------------------------------------------------------------------
# THE ALIAS — the gap that made a runtime impossible
# ----------------------------------------------------------------------
def test_the_composition_binds_the_name_the_source_actually_uses():
    """`needs` says "numpy"; only `imports` says the source calls it `np`.
    Composing from `needs` alone would have to guess the convention."""
    composed = fr.compose(decompose(SCRIPT), dataset_path=None).source
    assert "import numpy as np" in composed
    assert "import pandas as pd" in composed


def test_an_unusual_alias_is_honoured_not_guessed():
    frags = decompose("import numpy as acme\nx = acme.array([1, 2])\nprint(x)\n")
    composed = fr.compose(frags, dataset_path=None).source
    assert "import numpy as acme" in composed


def test_a_from_import_keeps_its_binding():
    frags = decompose(
        "from statistics import mean as avg\nm = avg([1, 2, 3])\nprint(m)\n")
    composed = fr.compose(frags, dataset_path=None).source
    assert "from statistics import mean as avg" in composed


# ----------------------------------------------------------------------
# WHAT THE COMPOSITION REFUSES
# ----------------------------------------------------------------------
def test_a_module_outside_the_providable_set_is_refused():
    """`needs` is EXECUTED as an import. A row edited between decomposition and
    replay — or written by an older version — must not be able to name `os` and
    be obeyed."""
    smuggled = [Fragment(index=1, total=1, source="x = 1", needs=["os"],
                         imports=[{"module": "os", "alias": "os"}])]
    with pytest.raises(fr.FragmentRuntimeError, match="does not supply"):
        fr.compose(smuggled)


def test_a_fragment_that_carries_an_import_is_not_a_fragment():
    forged = [Fragment(index=1, total=1, source="import os\nx = os.getcwd()")]
    with pytest.raises(fr.FragmentRuntimeError, match="not a fragment"):
        fr.compose(forged)


def test_unparseable_source_is_refused_rather_than_admitted():
    broken = [Fragment(index=1, total=1, source="x = (")]
    with pytest.raises(fr.FragmentRuntimeError):
        fr.compose(broken)


def test_no_fragments_is_an_error_not_an_empty_program():
    with pytest.raises(fr.FragmentRuntimeError, match="no fragments"):
        fr.compose([])


# ----------------------------------------------------------------------
# READING A FAILURE BACK
# ----------------------------------------------------------------------
def test_a_stage_is_attributed_from_the_line_the_traceback_quotes():
    """LINE NUMBERS DO NOT SURVIVE. The sandbox prepends its own preamble, so
    line 39 of the executed file is not line 39 of what was composed — measured,
    a line-number map put the failure one stage late. The text a traceback
    quotes does survive the offset."""
    sources = fr.ordered_sources(decompose(SCRIPT))
    error = (
        'Traceback (most recent call last):\n'
        '  File "/tmp/whatever.py", line 39, in <module>\n'
        '    n = len(df)\n'
        'ValueError: boom\n'
    )
    owner = fr._stage_from_traceback(error, sources)
    assert owner is not None
    assert "n = len(df)" in dict(sources)[owner]


def test_an_ambiguous_line_is_not_attributed_to_a_guess():
    """The same statement in two stages has no single owner. A confident wrong
    stage number sends a reader to rewrite the wrong piece of the analysis."""
    sources = [(1, "x = 1"), (2, "x = 1")]
    error = ('  File "/tmp/x.py", line 9, in <module>\n    x = 1\n'
             'ValueError: boom\n')
    assert fr._stage_from_traceback(error, sources) is None


def test_no_error_attributes_nothing():
    assert fr._stage_from_traceback("", [(1, "x = 1")]) is None


def test_a_failing_stage_is_named(workspace):
    from app.engines.sandbox import ExecutionSandbox

    frags = decompose("x = 1\ny = x / 0\nprint(y)\n")
    out = fr.run(frags, sandbox=ExecutionSandbox(workspace_path=workspace))
    assert not out.ok
    assert out.failed_stage == 2, (out.failed_stage, out.error[:300])
