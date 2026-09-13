"""Decomposing a promoted script into fragments that cannot run on their own.

Written after an audit found this module had 352 lines and NO tests. It had
been exercised once by a throwaway script and then reported as "built and
tested" — the same overstatement the rest of this suite exists to catch, made
about the suite's own coverage.

The property under test is not "it splits code up". It is that what comes out
CANNOT be reassembled into a working program: no imports, no I/O, and data
arriving only through names a runtime binds.
"""

import pytest

from app.engines.pipeline_fragments import (
    FragmentRefusal,
    decompose,
    is_self_sufficient,
)

SCRIPT = """
import pandas as pd
import numpy as np

df = pd.read_csv(DATASET_PATH)
tickets = df["support_tickets"]
churn = df["churned"]
r = np.corrcoef(tickets, churn)[0, 1]
n = len(df)
print(f"corr={r} n={n}")
"""


# ---------------------------------------------------------------------------
# The property that matters
# ---------------------------------------------------------------------------
def test_the_original_script_is_self_sufficient_and_the_fragments_are_not():
    """The whole point, stated as one assertion pair."""
    assert is_self_sufficient(SCRIPT) is True, "the fixture must be a runnable program"
    joined = "\n".join(f.source for f in decompose(SCRIPT))
    assert is_self_sufficient(joined) is False, (
        "concatenating every fragment reproduced a runnable program — the "
        "decomposition achieved nothing"
    )


def test_no_fragment_carries_an_import():
    """An import is what lets a snippet stand alone."""
    for fragment in decompose(SCRIPT):
        assert "import " not in fragment.source, fragment.source


def test_no_fragment_reads_the_dataset():
    """Loading data becomes the RUNTIME's job, not a step's."""
    for fragment in decompose(SCRIPT):
        assert "read_csv" not in fragment.source
        assert "DATASET_PATH" not in fragment.source


def test_the_dataset_load_becomes_a_runtime_binding():
    """`df` is required by later fragments and produced by none of them."""
    fragments = decompose(SCRIPT)
    provided = {name for f in fragments for name in f.provides}
    assert "df" not in provided, "a fragment still produces the frame itself"
    assert any("df" in f.requires for f in fragments), (
        "nothing asks for the frame, so the runtime would not know to bind it"
    )


# ---------------------------------------------------------------------------
# The binding contract
# ---------------------------------------------------------------------------
def test_every_fragment_states_what_it_needs_and_what_it_leaves():
    fragments = decompose(SCRIPT)
    assert len(fragments) >= 5, f"only {len(fragments)} stages"
    for i, f in enumerate(fragments, 1):
        assert f.index == i
        assert f.total == len(fragments)
        assert isinstance(f.requires, list) and isinstance(f.provides, list)


def test_a_name_is_required_only_where_it_crosses_a_boundary():
    """`r` is produced by one fragment and consumed by a later one."""
    by_provides = {name: f for f in decompose(SCRIPT) for name in f.provides}
    assert "r" in by_provides and "n" in by_provides
    consumer = next(f for f in decompose(SCRIPT) if "print" in f.source)
    assert "r" in consumer.requires and "n" in consumer.requires


def test_modules_are_declared_once_rather_than_imported():
    fragments = decompose(SCRIPT)
    assert set(fragments[0].needs) == {"pandas", "numpy"}
    assert all(not f.needs for f in fragments[1:]), (
        "the module list belongs to the run, not repeated on every stage"
    )


def test_a_module_alias_is_not_reported_as_a_missing_dependency():
    """`np` is supplied by the runtime from `needs`, so no fragment requires it."""
    for f in decompose(SCRIPT):
        assert "np" not in f.requires
        assert "pd" not in f.requires


def test_a_builtin_is_not_a_dependency():
    for f in decompose(SCRIPT):
        assert "len" not in f.requires
        assert "print" not in f.requires


def test_the_round_trip_keeps_the_contract():
    for f in decompose(SCRIPT):
        payload = f.as_dict()
        # `imports` joined the contract when a runtime was first written against
        # it: `needs` names the MODULE ("pandas") and nothing recorded the name
        # the source binds it to (`pd`), so the namespace could not be rebuilt
        # without assuming the conventional alias. The source still carries no
        # import — that property is untouched; this is the metadata beside it.
        assert set(payload) == {
            "index", "total", "source", "requires", "provides", "needs", "imports",
        }


# ---------------------------------------------------------------------------
# What it refuses — a fragment that could run alone is not a fragment
# ---------------------------------------------------------------------------
def test_a_step_that_writes_its_own_output_is_refused():
    with pytest.raises(FragmentRefusal) as e:
        decompose("import pandas as pd\ndf = pd.read_csv('a.csv')\ndf.to_csv('out.csv')")
    assert "to_csv" in str(e.value)
    assert "lifted out and run" in str(e.value)


def test_an_import_the_runtime_does_not_supply_is_refused():
    with pytest.raises(FragmentRefusal) as e:
        decompose("import subprocess\nx = subprocess.run(['ls'])")
    assert "subprocess" in str(e.value)


def test_shelling_out_is_refused():
    with pytest.raises(FragmentRefusal):
        decompose("import os\nos.system('ls')")


def test_code_that_does_not_parse_is_refused_with_the_reason():
    with pytest.raises(FragmentRefusal) as e:
        decompose("def (")
    assert "does not parse" in str(e.value)


@pytest.mark.parametrize("empty", ["", "   ", "\n\n"])
def test_nothing_to_decompose_is_refused(empty):
    with pytest.raises(FragmentRefusal):
        decompose(empty)


def test_imports_only_is_refused():
    with pytest.raises(FragmentRefusal) as e:
        decompose("import pandas as pd\nimport numpy as np")
    assert "nothing to replay" in str(e.value)


def test_a_script_that_is_only_io_is_refused():
    with pytest.raises(FragmentRefusal) as e:
        decompose("import pandas as pd\ndf = pd.read_csv('a.csv')")
    assert "no analysis left" in str(e.value)


# ---------------------------------------------------------------------------
# Ceilings, stated honestly
# ---------------------------------------------------------------------------
def test_a_comprehension_variable_is_not_treated_as_a_dependency():
    """It never crosses the fragment boundary."""
    code = "import numpy as np\nvals = [1, 2, 3]\nsquares = [x * x for x in vals]"
    fragments = decompose(code)
    consumer = next(f for f in fragments if "squares" in f.provides)
    assert "x" not in consumer.requires
    assert "vals" in consumer.requires


def test_a_function_definition_provides_its_name():
    code = "import numpy as np\ndef scale(v):\n    return v * 2\ny = scale(3)"
    fragments = decompose(code)
    assert any("scale" in f.provides for f in fragments)
    assert any("scale" in f.requires for f in fragments)


def test_is_self_sufficient_needs_BOTH_an_import_and_a_read():
    """Either alone is not a runnable program."""
    assert is_self_sufficient("import pandas as pd\nx = 1") is False
    assert is_self_sufficient("df = read_csv('a.csv')") is False
    assert is_self_sufficient("import pandas as pd\ndf = pd.read_csv('a.csv')") is True


def test_it_is_not_wired_into_promotion_yet():
    """Pinned so the gap is visible rather than assumed closed.

    `pipeline_engine.from_agent_steps` still stores a `run_python` step's code
    whole. Until it calls this, a promoted pipeline carries a self-sufficient
    script and everything above is potential rather than realised.
    """
    import pathlib

    engine = (pathlib.Path(__file__).resolve().parent.parent
              / "app" / "engines" / "pipeline_engine.py").read_text(encoding="utf-8")
    assert "pipeline_fragments" not in engine, (
        "from_agent_steps now uses the decomposer — wire this test to assert the "
        "promoted step holds fragments, and delete this reminder"
    )
