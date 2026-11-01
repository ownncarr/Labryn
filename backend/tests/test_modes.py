"""Execute mode, where the agent does not take part.

A workspace is in build mode (talk to the agent; it edits datasets, models and
pipelines) or execute mode (run, test and schedule what it already produced,
with the agent absent).

The whole difficulty is that last clause, because this product already has one
guarantee of exactly that shape and it is not a guarantee: the composer is
disabled during a run by three lines of client state in `ChatPanel.tsx`, and
the server accepts a mid-run chat POST quite happily. A promise kept only by a
disabled button is one the next client breaks by accident.

So the refusal is at the route, the mode is server-side state, and the last
test in this file is a tripwire over the whole API surface: any handler that
can start an LLM and does not refuse execute mode fails it.
"""

import ast
import inspect
import re
from pathlib import Path

import pytest

from app import store
from app.engines import modes

API = Path(__file__).resolve().parents[1] / "app" / "api"


@pytest.fixture()
def workspace(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = "proj-modes"
    store.upsert_project(pid, name="modes")
    return pid


# ---------------------------------------------------------------------------
# The value
# ---------------------------------------------------------------------------
def test_a_workspace_that_says_nothing_is_in_build_mode(workspace):
    """Every existing workspace has been talking to the agent. A migration
    that defaulted them to execute would have switched the product off."""
    row = store.get_project(workspace)
    assert modes.normalise(row.get("mode")) == modes.MODE_BUILD
    assert modes.DEFAULT_MODE == modes.MODE_BUILD


@pytest.mark.parametrize("junk", [None, "", "  ", "Build", "EXECUTE", "sideways", 7])
def test_an_unrecognised_stored_mode_does_not_break_a_workspace(junk):
    """Reading a strange value must not make a workspace unopenable. Case is
    folded, so a row written `Build` is not silently a different mode."""
    got = modes.normalise(junk)
    assert got in modes.MODES
    if str(junk).strip().lower() in modes.MODES:
        assert got == str(junk).strip().lower()
    else:
        assert got == modes.DEFAULT_MODE


def test_the_mode_persists(workspace):
    store.upsert_project(workspace, mode=modes.MODE_EXECUTE)
    assert modes.is_execute(store.get_project(workspace).get("mode"))
    store.upsert_project(workspace, mode=modes.MODE_BUILD)
    assert not modes.is_execute(store.get_project(workspace).get("mode"))


def test_switching_mode_does_not_disturb_anything_else(workspace):
    """`upsert_project` writes only non-None fields, and a mode switch must not
    be a way to blank a workspace's name or objective."""
    store.upsert_project(workspace, name="kept", objective="also kept")
    store.upsert_project(workspace, mode=modes.MODE_EXECUTE)
    row = store.get_project(workspace)
    assert row["name"] == "kept"
    assert row["objective"] == "also kept"


# ---------------------------------------------------------------------------
# The refusal
# ---------------------------------------------------------------------------
def test_build_mode_refuses_nothing():
    assert modes.refuse_if_execute(modes.MODE_BUILD, "Answering a message") is None
    assert modes.refuse_if_execute(None, "Answering a message") is None


def test_the_refusal_says_what_to_do_about_it():
    """A refusal that does not say how to proceed is a dead end. The user can
    change this, so the sentence has to name the switch."""
    said = modes.refuse_if_execute(modes.MODE_EXECUTE, "Answering a message")
    assert said
    assert "execute mode" in said
    assert "build mode" in said, "the refusal does not name the way out"
    assert "run, test and schedule" in said, (
        "the refusal does not say what execute mode DOES allow, so it reads as "
        "a failure rather than as a mode"
    )


def test_a_capability_that_needs_a_model_is_refused():
    """The load-bearing half, and it needs a capability that actually declares
    `requires.llm`.

    Asserting `permitted == (not cap.requires.llm)` over the REGISTRY looked
    like a test and was vacuous: every registered capability declares
    `llm=False`, so both sides are always True and `return True` satisfied it.
    Mutation testing is the only reason that was visible. A synthetic
    declaration is the only way to exercise the branch that matters.
    """
    from app.engines.capabilities import Capability, Requires

    def _noop(**_kw):
        return {}

    needs_a_model = Capability(
        id="synthetic_needs_llm",
        name="synthetic",
        summary="A capability that declares it needs a model.",
        description="Exists only to exercise the refusal branch.",
        input_schema={"type": "object", "properties": {}},
        output_type="Nothing",
        fn=_noop,
        requires=Requires(llm=True),
    )
    assert not modes.capability_permitted(needs_a_model), (
        "a capability declaring requires.llm was permitted in execute mode"
    )

    plain = Capability(
        id="synthetic_plain",
        name="synthetic",
        summary="A capability that needs no model.",
        description="Exists only to exercise the permitted branch.",
        input_schema={"type": "object", "properties": {}},
        output_type="Nothing",
        fn=_noop,
        requires=Requires(),
    )
    assert modes.capability_permitted(plain)


def test_every_replayable_capability_is_permitted():
    """Which is what makes the bench possible at all: execute mode has to be
    able to run a saved pipeline, and a saved pipeline is exactly these."""
    from app.engines.capabilities import get_registry
    from app.engines.pipeline_engine import REPLAYABLE

    registry = get_registry()
    assert REPLAYABLE, "nothing is replayable, so this checks nothing"
    for cap_id in REPLAYABLE:
        assert modes.capability_permitted(registry.get(cap_id)), (
            f"{cap_id} is replayable and would be refused in execute mode, so "
            f"the bench could not run a saved pipeline"
        )


# ---------------------------------------------------------------------------
# The tripwire
# ---------------------------------------------------------------------------
#: What "an LLM will run" looks like in a route handler. Taken from the actual
#: entry points: `projects.py` calls `understand(`, `workflows.py` constructs
#: an `AgentLoop(` and reads `llm_factory`.
LLM_MARKERS = ("understand(", "converse.", "AgentLoop(", "llm_factory", "get_llm(")

#: How a handler refuses. Either spelling — the two routers each have their own
#: helper, and requiring one name would be a third enumeration.
REFUSAL_MARKERS = ("refuse_if_execute", "_execute_mode_refusal")


def _functions(path: Path) -> tuple[dict[str, str], set[str]]:
    """Every module-level function in a file as source, and which are routes.

    Includes undecorated helpers, which is the correction that made this test
    mean anything: the first version looked only at decorated handlers, found
    ONE LLM-capable route, and tripped its own non-vacuity check. The real
    entry points are not in the handlers — `workflows.py` constructs its
    `AgentLoop` inside a helper the route calls.
    """
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    lines = src.splitlines()
    bodies: dict[str, str] = {}
    routes: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        bodies[node.name] = "\n".join(lines[node.lineno - 1 : node.end_lineno])
        if any("router." in ast.unparse(d) for d in node.decorator_list):
            routes.add(node.name)
    return bodies, routes


def _reaches(bodies: dict[str, str], seeds: set[str]) -> set[str]:
    """Functions that reach a seed, by name, to a fixed point.

    Textual call detection inside one module. Crude, and deliberately so: it
    over-approximates (a function merely MENTIONING a name counts), and for a
    guard about "can this possibly start an LLM" over-approximating is the
    safe direction — a false positive costs one added check, a false negative
    is an agent running in the mode whose promise is that it does not.
    """
    reaching = set(seeds)
    changed = True
    while changed:
        changed = False
        for name, body in bodies.items():
            if name in reaching:
                continue
            if any(f"{target}(" in body for target in reaching):
                reaching.add(name)
                changed = True
    return reaching


def test_no_route_can_start_an_llm_without_refusing_execute_mode():
    """THE guarantee, walked over the whole API surface.

    A new agent-facing route added without the check does not fail visibly —
    it quietly works in the mode whose entire promise is that it does not.
    """
    offenders: list[str] = []
    checked = 0
    for module in sorted(API.glob("*.py")):
        bodies, routes = _functions(module)
        if not bodies:
            continue

        # Functions that name an LLM entry point outright...
        seeds = {n for n, b in bodies.items() if any(m in b for m in LLM_MARKERS)}
        if not seeds:
            continue
        # ...and everything that can reach one.
        llm_capable = _reaches(bodies, seeds)
        # Same treatment for the refusal: a handler may refuse directly, or
        # through a helper that raises. Requiring it in the handler itself
        # would be a third enumeration of where guards may live.
        refusers = {n for n, b in bodies.items() if any(r in b for r in REFUSAL_MARKERS)}
        protected = _reaches(bodies, refusers) | refusers

        for name in sorted(routes & llm_capable):
            checked += 1
            if name not in protected:
                offenders.append(f"{module.name}::{name}")

    # Non-vacuous. If this finds nothing to check, `LLM_MARKERS` has gone stale
    # and the test passes by looking at nothing — the fault that let a moat
    # test search zero files and report a pass.
    assert checked >= 3, (
        f"only {checked} LLM-capable routes found; LLM_MARKERS is probably "
        f"stale and this test is checking almost nothing"
    )
    assert not offenders, (
        f"these routes can start an LLM and do not refuse execute mode: "
        f"{offenders}. Execute mode's whole promise is that the agent does not "
        f"take part."
    )


def test_both_spellings_of_starting_an_investigation_are_guarded():
    """There are two routes that start a run, and the comment beside the
    in-flight guard records why both matter: fixing one spelling leaves the
    other open, which is how the last four guards there were defeated."""
    from app.api import workflows

    bodies, _routes = _functions(API / "workflows.py")
    guarded = [
        name for name, body in bodies.items() if "_run_in_flight(project_id)" in body
    ]
    assert len(guarded) == 2, f"expected two start routes, found {guarded}"
    for name in guarded:
        body = bodies[name]
        assert "_execute_mode_refusal" in body, (
            f"{name} guards against a concurrent run and not against execute mode"
        )
    assert hasattr(workflows, "_execute_mode_refusal")


@pytest.fixture()
def api(temp_workspace, monkeypatch):
    """The projects router on an isolated store.

    A real client, because the first version of these two tests inspected
    source text — and the mutation that removed the validation left the
    grepped string behind in the error message, so the test passed against a
    route that accepted anything.
    """
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.projects import router as projects_router

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("proj-api-modes", name="api modes")
    app = FastAPI()
    app.include_router(projects_router, prefix="/api")
    return TestClient(app), "proj-api-modes"


def test_the_mode_route_refuses_a_mode_that_does_not_exist(api):
    """`normalise` would resolve it, and answering 200 would tell the caller
    its switch worked. Reading a strange stored value is forgiving; being
    ASKED for one is a caller bug."""
    client, pid = api
    res = client.patch(f"/api/projects/{pid}/mode", json={"mode": "sideways"})
    assert res.status_code == 400, res.text
    assert "sideways" in res.text
    # Still in the mode it was in.
    assert not modes.is_execute(store.get_project(pid).get("mode"))


def test_the_mode_route_switches_and_reports_the_new_mode(api):
    client, pid = api
    res = client.patch(f"/api/projects/{pid}/mode", json={"mode": "execute"})
    assert res.status_code == 200, res.text
    assert res.json()["mode"] == "execute"
    assert modes.is_execute(store.get_project(pid).get("mode"))


def test_a_missing_workspace_is_a_404_not_a_new_one(api):
    """`upsert_project` INSERTS. Without the existence check, switching the
    mode of a workspace that does not exist would create it."""
    client, _pid = api
    res = client.patch("/api/projects/proj-nope/mode", json={"mode": "execute"})
    assert res.status_code == 404, res.text
    assert store.get_project("proj-nope") is None


def test_the_chat_route_refuses_in_execute_mode(api):
    """End to end, through the actual route. This is the guarantee."""
    client, pid = api
    client.patch(f"/api/projects/{pid}/mode", json={"mode": "execute"})
    res = client.post(f"/api/projects/{pid}/chat", json={"message": "hello"})
    assert res.status_code == 409, res.text
    assert "execute mode" in res.text
    assert "build mode" in res.text, "the refusal does not name the way out"


def test_the_mode_reaches_the_client():
    from app.api import projects

    assert "mode=modes.normalise" in inspect.getsource(projects._to_schema), (
        "the mode is not on the project read, so no interface can show which "
        "mode a workspace is in"
    )


# ---------------------------------------------------------------------------
# The selector, rendered
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def topbar():
    """TopBar rendered for real, four ways.

    SSR of the live page cannot show this: `activeProject` is client state, so
    the server render has no workspace and the selector is correctly absent.
    And typechecking proves the code compiles, not that the branch is taken —
    which is the difference between a feature and a feature that could not
    run, a distinction this codebase has paid for five times.
    """
    import json
    import os
    import shutil
    import subprocess

    front = Path(__file__).resolve().parents[2] / "frontend"
    node = shutil.which("node")
    modules = front / "node_modules"
    if not node or not modules.is_dir():
        pytest.skip("node/node_modules unavailable; mode render probe skipped")
    probe = Path(__file__).with_name("mode_render_probe.js")
    proc = subprocess.run(
        [node, str(probe), str(front)],
        capture_output=True, text=True, timeout=180,
        env={**os.environ, "NODE_PATH": str(modules)},
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout)


#: The mode selector, cut out of the rendered header.
#:
#: PARSED, NOT GREPPED. These used to assert `'value="build"' in html`, which
#: is a substring of the whole document -- so the control could grow options
#: that are not modes at all and the assertion would not notice. It did: the
#: select now doubles as the workspace-surface router, and its values are
#: NAMESPACED (`mode:build`, `route:/bench`) precisely so the two kinds cannot
#: be confused. The old spelling `value="build"` no longer exists, and the
#: tests went red against a control that had become MORE correct, which is the
#: failure mode a substring assertion has.
_SELECT = re.compile(r'<select[^>]*aria-label="Workspace mode"[^>]*>(.*?)</select>', re.S)
#: `[^"]*`, not `[^"]+`: an empty-valued placeholder row used to pass the
#: namespace check by never MATCHING, which is a pass by accident and the
#: same class of defect the assertion below exists to catch. It is now
#: matched and exempted deliberately, where the exemption is readable.
_OPTION = re.compile(r'<option value="([^"]*)"([^>]*)>')


def _modes(html: str) -> dict[str, bool]:
    """`{mode: is_selected}` for the mode options only, ignoring the routes."""
    block = _SELECT.search(html)
    assert block, "there is no mode selector in this render"
    options = _OPTION.findall(block.group(1))
    modes_offered = {
        value.split(":", 1)[1]: "selected" in rest
        for value, rest in options
        if value.startswith("mode:")
    }
    # EVERY option is namespaced, not merely one of them.
    #
    # The namespace is the whole reason a mode and a route cannot be confused
    # in one control, and this is the assertion that proves it INTACT. Two
    # weaker versions were written first and a peer's mutation probe found both,
    # which is why the strong form is here and not the obvious one:
    #
    #   `modes_offered` alone      — a control that dropped every prefix went
    #                                red saying "no modes are offered", which
    #                                is not what happened.
    #   `modes_offered or not      — a control where ONE mode lost its prefix
    #    options`                    went red with the wrong sentence, and one
    #                                where only the ROUTES lost theirs was
    #                                SILENT: at least one value still carried a
    #                                prefix, so "intact" was never checked.
    #
    # No route can be READ as a mode under any of them, because the filter is
    # the prefix — so the cost was never a wrong verdict, only a guard whose
    # comment claimed more than it checked.
    # WHAT THE RULE IS ABOUT: options the reader can CHOOSE. A disabled prompt
    # row ("Choose a mode…") and an empty-valued placeholder are neither a mode
    # to write nor a surface to route to, so the claim above does not reach
    # them — and refusing them would be this guard owning an opinion about a
    # row nobody can select. Found by a peer testing the direction none of the
    # previous rounds did: every earlier fix here made the assertion WIDER, and
    # a guard just widened to close an under-refusal has had its over-refusal
    # untested by construction. `LOOP.md`: "a guard that cries wolf is deleted
    # by the next person it annoys."
    #
    # Priced: 0 of the renders the control produces today, so this costs
    # nothing now and stops costing a future placeholder everything.
    bare = [v for v, rest in options if ":" not in v and v and "disabled" not in rest]
    assert not bare, (
        f"these options are not namespaced: {bare}. Every value in this "
        "control must say which KIND it is — a mode to write or a surface to "
        "route to — and a bare value cannot be told from either."
    )
    return modes_offered


def test_the_selector_shows_the_mode_the_workspace_is_in(topbar):
    """Both words are always visible — the selector is a `<select>`, not a
    toggle whose single label the reader has to interpret — so the assertion
    is on which one is SELECTED.

    Which is what this docstring always said and what the assertion under it
    could not do: `"selected" in html` is true of any render with any option
    selected, including the wrong one.
    """
    assert set(_modes(topbar["build"])) == {"build", "execute"}, (
        "both modes must be offered; a mode the reader cannot choose is a "
        "state they cannot leave"
    )
    for mode in ("build", "execute"):
        chosen = [m for m, sel in _modes(topbar[mode]).items() if sel]
        assert chosen == [mode], (
            f"the workspace is in {mode!r} and the box shows {chosen} — a UI "
            "showing a mode the server is not in is exactly the disagreement "
            "this control exists to remove"
        )


def test_selector_offers_only_build_execute_and_design(topbar):
    block = _SELECT.search(topbar["build"])
    assert block is not None
    assert [value for value, _ in _OPTION.findall(block.group(1))] == [
        "mode:build", "mode:execute", "route:/design",
    ]


def test_a_workspace_with_no_stored_mode_reads_as_build(topbar):
    """`mode` is absent on a response from a build before the column existed.
    It must render as build, not as an empty box."""
    assert [m for m, sel in _modes(topbar["unset"]).items() if sel] == ["build"]


def test_there_is_no_mode_selector_without_a_workspace(topbar):
    """The mode belongs to a workspace. A selector on the home screen would be
    setting the mode of nothing."""
    assert "Workspace mode" not in topbar["none"]
