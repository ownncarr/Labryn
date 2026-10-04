"""A run artifact must carry what the run produced — all of it, from one place.

THE FIELD RESULT THIS GUARDS. "routeLog: None, 0 divergence entries" was
reported as evidence that the router does nothing on a planless run. The run had
filed a SEVEN-STEP PLAN. `run_dabstep.py::_write` emitted no `route_log` key at
all, and an absent key and a null value are indistinguishable downstream — so
the measurement was of the writer, and `agent_loop.py` was edited on the
strength of it before the finding was walked back.

THE REGRESSION THIS CATCHES IS NOT THE OLD BUG, IT IS THE NEXT WRITER. Three
runners existed and all three hand-copied the `LoopResult` fields into their own
dict; each dropped a different subset. Fixing the three is worth nothing if the
fourth is written the same way, so the test is over the SHAPE of the source: a
script that drives `AgentLoop` and writes an artifact must get the result half
from `run_artifact.result_fields`.

It is deliberately a source check and not a behaviour check. Running a benchmark
costs money and a network; the property being protected is "there is one
spelling of a result", and that is visible in the text.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
SCRIPTS = BACKEND / "scripts"


def _runner_scripts() -> list[Path]:
    """Every script that drives a run and writes an artifact."""
    out = []
    for path in sorted(SCRIPTS.rglob("*.py")):
        text = path.read_text(encoding="utf-8", errors="replace")
        if "AgentLoop(" in text and "write_text(json.dumps(" in text:
            out.append(path)
    return out


def test_there_is_at_least_one_runner_to_check():
    """A guard that silently matches nothing passes forever."""
    assert _runner_scripts(), "no benchmark runner found; the glob is wrong"


@pytest.mark.parametrize("path", _runner_scripts(), ids=lambda p: p.name)
def test_the_runner_does_not_spell_a_result_for_itself(path: Path):
    text = path.read_text(encoding="utf-8", errors="replace")
    assert "result_fields(" in text, (
        f"{path.name} writes an artifact without `run_artifact.result_fields`. "
        "Every writer that hand-copies LoopResult fields drops the ones its "
        "author did not need, and a dropped field reads downstream as a zero."
    )
    # The fields it must NOT be re-deriving for itself. `getattr(result, ...)`
    # for one of these is a second spelling starting up again.
    for field in ("route_log", "divergence", "pre_registration", "partial"):
        assert f'getattr(result, "{field}"' not in text, (
            f"{path.name} reads {field} off the result itself; "
            "`result_fields` owns that."
        )


@pytest.mark.parametrize("path", sorted((SCRIPTS / "benchmarks" / "field09").glob("*.py")),
                         ids=lambda p: p.name)
def test_current_acceptance_scripts_have_no_demo_mode(path: Path):
    """The stopping milestone must be measured through real stores/runs only."""
    text = path.read_text(encoding="utf-8", errors="replace")
    assert "--demo" not in text
    assert "demo ok" not in text.lower()


def test_an_absent_producer_is_not_a_zero():
    """The whole invariant, in one assertion, without a subprocess.

    A pre-`run_artifact` artifact has no `route_log` KEY. Scoring it must yield
    `None` — not 0.0, which is a claim that the harness offered routes and the
    run ignored every one.
    """
    sys.path.insert(0, str(SCRIPTS / "benchmarks"))
    import eval_metrics as em

    steps = [{"index": 0, "tool": "read_file", "args": {"path": "a"}, "ok": True}]
    absent = em.score({"steps": steps})
    present = em.score({"steps": steps, "route_log": []})

    assert absent["routerObedienceShare"] is None
    assert absent["routesOffered"] is None
    assert "route_log" not in absent["producersPresent"]

    # present-but-empty is a DIFFERENT fact: the harness looked and had nowhere
    # to point. Still no rate — a rate over zero routes is not 0% and not 100%.
    assert present["routesOffered"] == 0
    assert present["routerObedienceShare"] is None
    assert "route_log" in present["producersPresent"]
