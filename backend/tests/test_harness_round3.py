"""The file EXTENSION decided whether a correct answer could be cited.

MEASURED, DABstep 1464: the run computed all 416 gold fee ids, wrote them to a
`.txt`, and the harness never offered that file to the replayer — because
`_DATA_SUFFIXES` listed five extensions and `.txt` was not one of them. Rename
the same bytes to `.csv` and the identical run is admitted.

The gate was never the guarantee. `replay.Verdict.admissible` is: it re-runs the
recorded procedure over the user's originals, demands byte equality, and demands
that the output MOVE when the inputs are perturbed. That is what stops a script
typing its numbers out as literals, and it does not consult the filename. The
suffix list is a cost filter in front of it — "do not replay a script to certify
a PNG" — and a cost filter that silently discards correct answers is the more
expensive of the two mistakes.

These checks are written to fail on the code as it stood before this round.
"""
from pathlib import Path

import pandas as pd
import pytest

from app.engines import agent_loop
from app.engines.replay import digest

#: The same rows, twice, under two names. Everything about the procedure, the
#: inputs and the bytes is identical; only the extension differs. That is the
#: whole experiment — anything the two files are treated differently for can
#: only be the name.
_TWO_NAMES = (
    "import pandas as pd\n"
    "df = pd.read_csv('data/real.csv')\n"
    "out = df[df['kind'] == 'a'][['fee']]\n"
    "out.to_csv('data/picked.csv', index=False)\n"
    "out.to_csv('data/picked.txt', index=False)\n"
    "print('wrote', len(out), 'rows')\n"
)


@pytest.fixture
def loop(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop
    from app.engines import workspace_tools as wt

    pid = "proj-round3"
    data = tmp_path / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"fee": [10.0, 20.0, 30.0, 40.0], "kind": list("aabb")}).to_csv(
        data / "real.csv", index=False)
    built = AgentLoop(pid, dataset_path="data/real.csv")
    built._replayer.remember_originals(wt.resolve_in_project(pid, "."))
    return built


@pytest.fixture
def written(loop):
    """One real `run_python` step, with the bookkeeping `run` performs."""
    before = loop._workspace_snapshot()
    loop._execute("run_python", {"tool": "run_python", "code": _TWO_NAMES}, 1)
    paths, _check = loop._note_model_writes(before)
    assert paths, "the script wrote nothing; the fixture is broken, not the gate"
    loop._replayer.remember_procedure(paths, _TWO_NAMES, 1)
    return {Path(str(p)).name: str(p) for p in paths}


def _gate(path: str) -> bool:
    """The harness's own filter, exactly as `run` applies it.

    Reads EITHER constant deliberately, so the same check can be run against the
    code before and after the inversion. A check that fails with AttributeError
    proves that a rename happened; it says nothing about behaviour, and the
    whole claim here is about behaviour.
    """
    skipped = getattr(agent_loop, "_SKIPPED_FOR_REPLAY", None)
    if skipped is not None:
        return not str(path).lower().endswith(skipped)
    return str(path).lower().endswith(agent_loop._DATA_SUFFIXES)


# ----------------------------------------------------------------------
# THE EVIDENCE IS THE SAME. ONLY THE NAME DIFFERS.
# ----------------------------------------------------------------------
def test_the_replayer_does_not_care_what_the_file_is_called(written, loop):
    """PIN THE PREMISE. If the two verdicts differed, the gate would be
    defensible and this whole change would be wrong."""
    assert digest(Path(written["picked.csv"])) == digest(Path(written["picked.txt"])), (
        "the fixture wrote different bytes; the comparison below would be about "
        "content rather than about the name")
    as_csv = loop._verify_replay(written["picked.csv"])
    as_txt = loop._verify_replay(written["picked.txt"])
    assert as_csv is not None and as_txt is not None
    assert as_csv.reproduced == as_txt.reproduced is True
    assert as_csv.derived == as_txt.derived is True
    assert as_csv.admissible == as_txt.admissible is True, (
        f"csv={as_csv.detail!r} txt={as_txt.detail!r}")


def test_a_file_the_replayer_would_certify_is_offered_to_it(written):
    """FAILS BEFORE: `.txt` was not in `_DATA_SUFFIXES`, so the admissible file
    above was never handed to `_verify_replay` at all. 416 correct ids, and the
    harness declined to look at them because of four characters."""
    assert _gate(written["picked.csv"]), "the fixture's control case"
    assert _gate(written["picked.txt"]), (
        "a file the replayer certifies is still filtered out before it is asked")


@pytest.mark.parametrize("name", [
    "answer.txt", "ids.md", "table.html", "rows.xlsx", "notes.log", "x.yaml",
])
def test_anything_that_could_carry_a_figure_reaches_the_replayer(name):
    """The GENERAL statement, which is the point — 1464 is one instance.

    A figure can be read out of a text file, a markdown table, an HTML table, a
    spreadsheet. None of these were reachable, and none of them is a benchmark:
    every analyst writes at least one of them."""
    assert _gate(name), f"{name} cannot be cited, on the strength of its name"


@pytest.mark.parametrize("name", [
    "plot.png", "chart.jpg", "fig.svg", "report.pdf", "model.pkl", "w.joblib",
    "bundle.zip",
])
def test_the_png_argument_still_holds(name):
    """THE OTHER SIDE, and without it this change is just "admit everything".

    The comment that justified the old list argued that replaying a whole script
    to certify a PNG buys nothing, because no claim is ever cited from one. That
    argument was sound. It is kept; what it never reached was `.txt`."""
    assert not _gate(name), f"{name} would now cost a replay that buys nothing"


def test_the_filter_is_a_cost_filter_and_says_so():
    """A guard and an optimisation must not be confused for one another.

    `admissible` is the guarantee — reproduced AND derived-from-the-inputs — and
    it does not consult the filename. If a future edit ever makes the suffix
    list load-bearing for admission, this is the check that should stop it.
    """
    from app.engines.replay import Verdict

    assert Verdict(True, "", derived=True).admissible is True
    assert Verdict(True, "", derived=False).admissible is False
    assert Verdict(True, "", derived=None).admissible is False
    assert Verdict(False, "", derived=True).admissible is False


# ----------------------------------------------------------------------
# TOLERATED, NOT OFFERED. The distinction, pinned from both sides.
# ----------------------------------------------------------------------
def test_search_files_still_honours_a_path_it_does_not_advertise(loop):
    """The runtime half of `_tolerated`, which is the half that must not regress.

    MEASURED, DABstep 1753: `search_files(regex=..., path=<a file>)` scanned
    `**/*` and answered about the whole workspace while reporting success. The
    argument is honoured, and SAID, so the next call uses the argument the
    schema names."""
    out, ok, _err = loop._execute("search_files", {
        "tool": "search_files", "regex": "fee", "path": "data/real.csv"}, 1)
    assert ok
    assert "data/real.csv" in out and "was read as the glob" in out


def test_a_tolerated_key_is_not_advertised_to_the_model():
    """The schema half. FAILS BEFORE: reading `action.get("path")` in the
    `search_files` branch put `path` in its offered set, so the prompt carried
    `path`'s description — written for read/write/edit_file — in the same turn
    as `glob`'s sentence saying search_files has no `path`."""
    from app.engines.agent_loop import _arguments_each_tool_reads, PROPERTY_OWNERS

    assert _arguments_each_tool_reads()["search_files"] == frozenset({"glob", "regex"})
    assert "search_files" not in PROPERTY_OWNERS["path"]


def test_record_hypothesis_accepts_a_structured_falsifier_in_falsifier(loop):
    """MEASURED, BLADE crofoot: the model put the falsifier condition in the
    singular `falsifier` slot as an object. That is semantically better than
    prose, so the harness should use it rather than stop at schema_failure."""
    out, ok, err = loop._execute("record_hypothesis", {
        "tool": "record_hypothesis",
        "hypothesis": "relative group size has no effect on winning",
        "falsifier": {"statistic": "p_value", "comparator": "<", "threshold": 0.05},
        "feature": "n_focal",
        "target": "win",
        "direction": "null",
        "effect_measure": "coefficient",
    }, 1)

    assert ok, (err, out)
    stored = loop.registered["n_focal"]
    assert stored["falsifier"] == "p_value < 0.05"
    structured = stored["structured"]
    assert structured is not None
    assert [f.to_dict() for f in structured.falsifiers] == [
        {"statistic": "p_value", "comparator": "<", "threshold": 0.05}
    ]


def test_the_action_schema_allows_structured_singular_falsifiers():
    """The executor fix is useless if local schema validation kills the action
    before dispatch."""
    from app.engines.agent_loop import compressed_action_schema
    from app.engines.llm.schema import validate

    action = {
        "thought": "pre-register before testing",
        "tool": "record_hypothesis",
        "hypothesis": "relative group size has no effect on winning",
        "falsifier": {"statistic": "p_value", "comparator": "<", "threshold": 0.05},
        "feature": "n_focal",
        "target": "win",
    }

    assert validate(action, compressed_action_schema({"record_hypothesis"})) == []
