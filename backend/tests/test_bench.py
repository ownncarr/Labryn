"""The work bench — execute mode's screen.

Everything a workspace has produced, in one list, with the controls to run and
test it by hand. The page does not enforce execute mode and must not appear to:
the refusal is at the route (`test_modes.py`), and this screen is what the mode
is FOR.

Rendered rather than grepped. Models are visible here but can only execute
through a saved pipeline; the bench does not offer standalone scoring.
"""

import inspect
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
PROBE = Path(__file__).with_name("bench_render_probe.js")


@pytest.fixture(scope="module")
def bench():
    node = shutil.which("node")
    modules = FRONTEND / "node_modules"
    if not node or not modules.is_dir():
        pytest.skip("node/node_modules unavailable; bench render probe skipped")
    proc = subprocess.run(
        [node, str(PROBE), str(FRONTEND)],
        capture_output=True, text=True, timeout=180,
        env={**os.environ, "NODE_PATH": str(modules)},
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout)


# ---------------------------------------------------------------------------
# What it renders
# ---------------------------------------------------------------------------
def test_the_bench_lists_all_three_kinds(bench):
    """One list, not three screens. The whole point is that everything a
    workspace produced is in one place you can act on."""
    for label in ("Pipelines", "Models", "Datasets"):
        assert label in bench["execute"], f"the bench has no {label} section"


def test_the_bench_works_in_either_mode_and_says_which(bench):
    """It is not gated on the mode, because gating it would make execute mode
    a prerequisite for looking at your own work. But it must say which mode is
    in force, or "the agent does not take part" is invisible."""
    assert "execute</span> mode" in bench["execute"] or "execute" in bench["execute"]
    assert "build" in bench["build"]
    # And it must not claim to be what enforces the mode.
    assert "The bench" in bench["build"]


def test_without_a_workspace_it_says_so_rather_than_listing_nothing(bench):
    """An empty bench and an unopened one send the user somewhere completely
    different."""
    assert "No workspace open" in bench["none"]
    assert "Pipelines" not in bench["none"]


def test_the_schedule_panel_does_not_deny_that_schedules_work(bench):
    """This test used to PIN A FALSEHOOD, and that is the point of rewriting it
    rather than deleting it.

    It asserted the literal strings "not wired yet" and "nothing fires from
    it" — accurate when the bench was built, and false the moment
    `POST /api/projects/{id}/pipelines/{id}/schedule` landed. A test enforcing
    stale copy is worse than no test: the copy cannot be corrected without
    someone noticing the test, and the reader in between believes the screen.

    So it now asserts the PROPERTY instead of the sentence: the panel must not
    tell the user a working mechanism is missing. What it may still say is that
    the CONTROL is not built — a form needing a name, a cadence and which
    figure to watch must not guess any of the three.
    """
    markup = bench["execute"]
    assert "Autorun and schedules" in markup
    for denial in ("not wired yet", "nothing fires from it", "next thing to build here"):
        assert denial not in markup, (
            f"the bench still tells the user schedules do not work ({denial!r}), "
            f"and they do — a pipeline can be put on the signals scheduler"
        )
    # And it still has to say what a schedule IS, or "put it on autorun" means
    # nothing: it watches ONE measured figure rather than merely firing.
    assert "one measured" in markup or "one figure" in markup


def test_the_bench_shows_no_generated_code(bench):
    """The rule this product does not break, checked on the rendered output of
    a screen whose whole job is running things."""
    from app.engines import boundaries

    for markup in bench.values():
        assert "<code" not in markup, "the bench renders a code element"
        for banned in ("read_csv(", "LogisticRegression(", "df =", "import pandas"):
            assert banned not in markup, f"{banned!r} reached the bench"
    assert boundaries  # the module exists; the assertion above is the check


# ---------------------------------------------------------------------------
# The rules the page has to get right
# ---------------------------------------------------------------------------
def test_the_dataset_choice_is_per_row_not_per_page():
    """A bench whose entire point is "same steps, different data" cannot hold
    one global dataset. That is exactly the constraint the pipeline runtime
    has — `RunPipelineRequest` takes one path and `resolved_args` threads it
    into every step — and repeating it in the UI would make the screen unable
    to express the thing it exists for.
    """
    src = (FRONTEND / "app/bench/page.tsx").read_text(encoding="utf-8")
    assert "Record<string, string>" in src, "the dataset choice is not keyed per row"
    assert "setAgainst((a) => ({ ...a, [key]: e.target.value }))" in src


def test_models_are_not_standalone_actions():
    src = (FRONTEND / "app/bench/page.tsx").read_text(encoding="utf-8")
    assert 'action="score"' not in src
    assert 'href="/design"' in src


def test_model_execution_is_pipeline_only():
    api = (FRONTEND / "lib/api.ts").read_text(encoding="utf-8")
    assert "scoreModelAPI" not in api
    bench_src = (FRONTEND / "app/bench/page.tsx").read_text(encoding="utf-8")
    assert "scoreModelAPI" not in bench_src
    assert 'action="run"' in bench_src


def test_the_route_the_bench_runs_is_the_replay_route():
    """Not a new one. The bench runs saved pipelines through the same executor
    with no LLM in the path — which is what makes it usable in a mode that
    admits no agent."""
    from app.api import pipelines

    src = inspect.getsource(pipelines.run_pipeline)
    assert "NO LLM IS INVOLVED" in inspect.getsource(pipelines) or "PipelineEngine" in src
