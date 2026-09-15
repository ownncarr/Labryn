"""`path` and `output_path` are spelled the same way, so they must resolve the same way.

`transform_data` takes both. `path` arrives already resolved against the
WORKSPACE ROOT; `output_path` was then joined onto the SOURCE FILE'S DIRECTORY.
Two rules, two arguments, one call -- and nothing the model can see says so.

MEASURED, BLADE `reading` on gpt-oss-20b. The model sent

    path="data/reading.csv", output_path="data/reading_dyslexic.csv"

-- both spelled identically, the only sane assumption -- and the file landed at
`data/data/reading_dyslexic.csv`. The harness reported that doubled path back
as `readBackAs` and told the run to use it. The run then spent FIFTEEN
consecutive `list_files` calls hunting for its own output, and died at its step
ceiling having measured one thing, on 612,489 tokens and 41 calls.

THE MISMATCH WAS KNOWN AND PAPERED OVER. `readBackAs` exists for it, and
`agent_loop._norm` compares BASENAMES rather than paths because "a run names
output_path='avg_fee.txt' and the file lands at data/avg_fee.txt". Both
workarounds exist to survive a disagreement that should not exist.
"""
import pandas as pd
import pytest

from app.engines.data_engine import TransformError, transform_dataset

OPS = [{"op": "filter", "query": "k == 1"}]


@pytest.fixture()
def project(tmp_path):
    (tmp_path / "data").mkdir()
    pd.DataFrame({"a": [1, 2, 3], "k": [1, 0, 1]}).to_csv(
        tmp_path / "data" / "src.csv", index=False)
    return tmp_path


def _out(result, root):
    from pathlib import Path
    return Path(result["outputPath"]).resolve().relative_to(root.resolve()).as_posix()


def test_the_measured_call_no_longer_doubles(project):
    """The exact pair of arguments from the run, pinned."""
    got = transform_dataset(str(project / "data" / "src.csv"), OPS,
                            "data/reading_dyslexic.csv", output_root=str(project))
    assert _out(got, project) == "data/reading_dyslexic.csv"


def test_the_output_lands_exactly_where_it_was_asked_for(project):
    """Which is what makes `readBackAs` agree with the request instead of
    contradicting it."""
    for asked in ("data/out.csv", "out.csv", "data/sub/out.csv"):
        got = transform_dataset(str(project / "data" / "src.csv"), OPS,
                                asked, output_root=str(project))
        assert _out(got, project) == asked


def test_the_file_is_really_there(project):
    """Not merely reported -- a path the model can pass straight back."""
    from pathlib import Path
    got = transform_dataset(str(project / "data" / "src.csv"), OPS,
                            "data/clean.csv", output_root=str(project))
    assert (project / "data" / "clean.csv").exists()
    assert Path(got["outputPath"]).exists()
    assert len(pd.read_csv(project / "data" / "clean.csv")) == 2


def test_without_a_root_it_still_lands_beside_the_source(project):
    """NON-VACUITY for the other callers.

    `capabilities._data_transform` is reached from places that hand this
    function a bare filesystem path and no workspace. Their meaning of a
    relative `output_path` is unchanged.
    """
    got = transform_dataset(str(project / "data" / "src.csv"), OPS, "out.csv")
    assert _out(got, project) == "data/out.csv"


def test_the_default_name_is_unaffected(project):
    got = transform_dataset(str(project / "data" / "src.csv"), OPS, None,
                            output_root=str(project))
    assert _out(got, project) == "src__transformed.csv"


# --------------------------------------------------------------------------
# Containment. A root to resolve against must not become a way out of it.
# --------------------------------------------------------------------------

@pytest.mark.parametrize("escape", ["../out.csv", "data/../../out.csv"])
def test_an_escaping_output_path_is_still_refused(project, escape):
    with pytest.raises(TransformError):
        transform_dataset(str(project / "data" / "src.csv"), OPS, escape,
                          output_root=str(project))


def test_an_absolute_output_path_is_still_refused(project):
    with pytest.raises(TransformError):
        transform_dataset(str(project / "data" / "src.csv"), OPS,
                          str(project / "anywhere.csv"), output_root=str(project))


def test_the_registry_actually_accepts_the_argument(project):
    """THE CALL IS MADE, not read.

    SHIPPED BROKEN, and this test is why. `transform_data` goes through the
    capability registry, which validates argument NAMES against the descriptor's
    `input_schema`. `output_root` was added to the function and not to the
    descriptor, so every call came back

        InvalidArguments: data_transform: unknown argument(s) ['output_root']
        remediation: Accepted arguments: ['dataset_path', 'ops', 'output_path'].

    -- 5 of 5 `transform_data` calls across a 50-task batch, a 100% failure rate
    on the engine's main data verb, in a commit whose own test suite was green.

    That test asserted the call site's SOURCE TEXT contained `project_root(pid)`.
    It did, and the feature was dead anyway: a source-string check cannot see a
    schema two modules away. This one invokes the registry the way the loop
    does, so the two halves of the wiring have to agree.
    """
    from app.engines.capabilities import get_registry

    out = get_registry().invoke(
        "data_transform",
        dataset_path=str(project / "data" / "src.csv"),
        ops=OPS,
        output_path="data/registry.csv",
        output_root=str(project),
    )
    assert _out(out, project) == "data/registry.csv"
    assert (project / "data" / "registry.csv").exists()


def test_the_declared_arguments_match_what_the_function_takes():
    """Derived, so the next argument cannot drift the same way.

    The descriptor's `input_schema` and the Python signature are two statements
    of one fact, and nothing made them agree.
    """
    import inspect

    from app.engines.capabilities import _data_transform, get_registry

    spec = get_registry().get("data_transform")
    declared = set(spec.input_schema["properties"])
    actual = set(inspect.signature(_data_transform).parameters)
    assert declared == actual, (
        f"declared but not taken: {sorted(declared - actual)}; "
        f"taken but not declared: {sorted(actual - declared)}"
    )


def test_the_agent_loop_passes_the_same_root_it_resolved_path_with():
    """The two lines must not drift apart again.

    Read off the source: `dataset_path` goes through `resolve_in_project` and
    `output_root` through `project_root`, and those are the same root by
    construction in `workspace_tools`.
    """
    import inspect
    from app.engines import agent_loop

    src = inspect.getsource(agent_loop)
    # Wide enough to clear the comment between the two arguments; a window that
    # ends mid-token fails on its own slicing rather than on the code.
    call = src[src.index('"data_transform"'):][:1200]
    assert "resolve_in_project(pid, path)" in call
    assert "project_root(pid)" in call, (
        "transform_data stopped passing the workspace root; output_path will "
        "resolve against the source directory again"
    )
