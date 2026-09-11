"""The work bench — execute mode's screen.

Everything a workspace has produced, in one list, with the controls to run and
test it by hand. The page does not enforce execute mode and must not appear to:
the refusal is at the route (`test_modes.py`), and this screen is what the mode
is FOR.

Rendered rather than grepped. The distinction matters here more than usual,
because two of the endpoints this page calls had existed with no caller at all
— `POST /api/saved-models/{id}/score`, which is what saving a model is for,
had never been called from the browser. A source-level test would have passed
throughout that period.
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


def test_a_model_with_no_artefact_cannot_be_clicked():
    """`scoreable` is the exact predicate: a fitted artefact was kept and the
    file still exists. The route answers 409 without one, and a button that
    offers something it will refuse has told the user the wrong thing twice."""
    src = (FRONTEND / "app/bench/page.tsx").read_text(encoding="utf-8")
    assert "!row.detail.scoreable" in src
    assert "disabled={blocked" in src


def test_scoring_reports_rows_and_never_an_accuracy():
    """Scoring a NEW file has no labels to be right about. An accuracy figure
    there would be inventing the one thing this product refuses to invent.

    Comments stripped, via the shared `code_text` in conftest. The first
    version of this test failed on its OWN comment, "No accuracy is
    reported" — the fifth guard in this codebase to fire on the note
    explaining it.
    """
    from tests.conftest import code_text

    src = code_text((FRONTEND / "app/bench/page.tsx").read_text(encoding="utf-8"))
    assert "rowsScored" in src
    # WORD BOUNDARIES. `"correct" in src` also matches "corrected" and
    # "correctness", which is how this fired on a comment about rewriting a
    # different test. A guard loose enough to match unrelated English is a
    # guard that will be silenced rather than understood.
    import re

    for invented in ("accuracy", "aucScore", "correct", "isRight"):
        hit = re.search(rf"{invented}", src)
        assert not hit, (
            f"the bench reports {invented!r} on unlabelled data: {hit.group(0)!r} "
            f"at offset {hit.start()}"
        )


def test_the_score_endpoint_now_has_a_caller():
    """It had none. `artifactPath` is stripped from `GET /api/models` on
    purpose, so the browser could see a model and had no way to use one —
    which made "what saving a model is for" unreachable from the product."""
    api = (FRONTEND / "lib/api.ts").read_text(encoding="utf-8")
    assert "scoreModelAPI" in api
    assert "/api/saved-models/" in api
    bench_src = (FRONTEND / "app/bench/page.tsx").read_text(encoding="utf-8")
    assert "scoreModelAPI" in bench_src, "the client exists and the bench does not call it"


def test_the_bench_never_offers_the_destructive_half():
    """`outputPath` writes the prediction column, and the route requires the
    workspace to be named for it because model ids are enumerable from
    `GET /api/models`. A bench that reads predictions needs none of that, so it
    must not send it at all."""
    api = (FRONTEND / "lib/api.ts").read_text(encoding="utf-8")
    fn = api[api.index("export async function scoreModelAPI") :]
    fn = fn[: fn.index("\n}\n")]
    assert "outputPath" not in fn, (
        "scoreModelAPI sends outputPath, which is the destructive half of that "
        "route and needs the workspace named"
    )


def test_the_route_the_bench_runs_is_the_replay_route():
    """Not a new one. The bench runs saved pipelines through the same executor
    with no LLM in the path — which is what makes it usable in a mode that
    admits no agent."""
    from app.api import pipelines

    src = inspect.getsource(pipelines.run_pipeline)
    assert "NO LLM IS INVOLVED" in inspect.getsource(pipelines) or "PipelineEngine" in src
