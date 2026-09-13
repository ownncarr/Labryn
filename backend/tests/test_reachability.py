"""Everything this product can do, something can actually reach.

A capability that nothing calls is not a feature, it is a liability wearing
one: it is carried in every review, it is described in every summary of what
the system does, and it works right up until someone relies on it.

This codebase has already paid for the reachable/unreachable gap twice, in the
same direction both times:

    map_relationships   registered in six name sets and missing from a seventh,
                        so its full specification was compressed to a headline
                        under "this workspace cannot use them right now" — on
                        exactly the turns it applied
    query_graph         added to the tool enum but written into the wrong list
                        element, which swallowed `map_relationships` out of the
                        catalogue the compressed prompt is built FROM

So this sweeps four layers rather than one, from the outside in: the tools a
model can name, the capabilities behind them, the modules those live in, and
the public functions inside those modules.

WHAT IT DOES NOT DO is assert that nothing is unreferenced. Route handlers are
reached by decorator, entry points by the runtime, schemas by serialisation —
a test that demanded every symbol have a caller would be noise within a week.
It pins the layers that CAN be checked exactly, and for the layer that cannot,
it pins a BUDGET: the known-unreferenced set may not grow silently.
"""
import ast
import inspect
import pathlib

import pytest

from app.engines import agent_loop
from app.engines.agent_loop import ACTION_SCHEMA, REQUIRED_ARGS, TOOL_CATALOGUE
from app.engines.capabilities import get_registry

APP = pathlib.Path(agent_loop.__file__).resolve().parents[1]
TOOLS = [str(t) for t in ACTION_SCHEMA["properties"]["tool"]["enum"]]

#: Loop control rather than capabilities: these end a turn, they do not do work.
CONTROL = {"finish", "summarise"}


def _sources() -> dict[pathlib.Path, str]:
    return {p: p.read_text(encoding="utf-8", errors="replace")
            for p in sorted(APP.rglob("*.py"))}


def _imported_names(text: str) -> set[str]:
    """Every module name this file imports, in any of the shapes Python allows.

    `import a.b`, `from a.b import c, d`, `import a as b` — a substring scan
    handles the first two badly and the third not at all.
    """
    try:
        tree = ast.parse(text)
    except SyntaxError:  # pragma: no cover
        return set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.update(alias.name.split("."))
        elif isinstance(node, ast.ImportFrom):
            for part in (node.module or "").split("."):
                names.add(part)
            names.update(alias.name for alias in node.names)
    return names


# ----------------------------------------------------------------------
# 1. TOOLS — a model can name it, so something must answer
# ----------------------------------------------------------------------
def test_every_tool_has_somewhere_to_be_executed():
    """A tool in the schema with no branch is one the model is invited to call
    and then told does not exist."""
    src = inspect.getsource(agent_loop)
    dispatched = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name):
            if node.left.id != "tool":
                continue
            for comparator in node.comparators:
                targets = ([comparator] if isinstance(comparator, ast.Constant)
                           else getattr(comparator, "elts", []))
                for element in targets:
                    if isinstance(element, ast.Constant) and isinstance(element.value, str):
                        dispatched.add(element.value)
    assert dispatched, "the scan itself broke"
    missing = set(TOOLS) - dispatched - CONTROL
    assert not missing, f"tools with no branch: {sorted(missing)}"


def test_every_tool_is_described_to_the_model():
    """`TOOL_CATALOGUE` is parsed from SYSTEM_RULES and the compressed prompt is
    built FROM it, so a tool missing from it is never mentioned at all."""
    catalogued = {name for name, _ in TOOL_CATALOGUE}
    missing = set(TOOLS) - catalogued
    assert not missing, f"tools with no line in the TOOLS block: {sorted(missing)}"


def test_the_tool_enum_has_no_duplicates():
    """A repeated enum member is rejected by some providers and silently
    deduplicated by others, so the surface depends on who is serving."""
    assert len(TOOLS) == len(set(TOOLS)), [t for t in TOOLS if TOOLS.count(t) > 1]


# ----------------------------------------------------------------------
# 2. CAPABILITIES — the registry behind the tools
# ----------------------------------------------------------------------
def test_every_registered_capability_is_named_somewhere_outside_the_registry():
    """A capability registered and never invoked is a feature nobody can use
    and everybody counts."""
    sources = _sources()
    orphans = []
    for cap in get_registry().list():
        cid = str(getattr(cap, "id", ""))
        if not cid:
            continue
        named = any(
            f'"{cid}"' in text or f"'{cid}'" in text
            for path, text in sources.items() if path.name != "capabilities.py"
        )
        if not named:
            orphans.append(cid)
    assert not orphans, f"capabilities nothing reaches: {sorted(orphans)}"


def test_every_registered_capability_can_be_described():
    """`invoke` on an unknown id raises; a registered one must at least resolve
    and carry the schema a caller needs to use it."""
    registry = get_registry()
    for cap in registry.list():
        assert getattr(cap, "id", ""), f"a capability with no id: {cap}"
        assert getattr(cap, "input_schema", None) is not None, (
            f"{cap.id} declares no input schema, so nothing can call it correctly"
        )


# ----------------------------------------------------------------------
# 3 & 4. MODULES AND FUNCTIONS — the budget, not an absolute
# ----------------------------------------------------------------------
#: Engine modules nothing in `app/` imports, each with the reason it is allowed.
#: A NEW name appearing here is the finding; the existing two are understood.
UNIMPORTED_ENGINES = {
    # A migration, run once against a live workspace. It has no caller by
    # design — the flip from SQLite to JSONL is an operation, not a feature.
    "migrate_jsonl",
    # THE NON-EXPORTABILITY MOAT, and the measurement that says what closing it
    # would actually cost.
    #
    # `pipeline_fragments` decomposes a stored script into stages of which none
    # is self-sufficient; `fragment_runtime` composes them back at execution
    # time and runs them through the ordinary sandbox. Both work, and
    # `test_fragment_runtime.py` proves the round trip: a script that runs
    # anywhere becomes fragments that do not, and the fragments still replay to
    # the right answer.
    #
    # Wiring them into `pipeline_engine` was tried and REVERTED. Storing
    # fragments instead of `code` failed 144 pipeline tests — 460 decomposition
    # refusals, ZERO runtime errors — with two reasons dominating:
    #
    #     "every statement in this step was I/O"
    #     "this step calls to_csv(), so it reaches the filesystem"
    #
    # That is not a wiring bug. `pipeline_fragments` is designed for a runtime
    # that HARVESTS each stage's outputs into bindings; `pipeline_engine`
    # passes data between steps through FILES — a step writes a csv and the
    # next one reads it. Fragments forbid exactly that, so the moat cannot
    # close until inter-step dataflow stops going through the filesystem.
    #
    # Left unwired deliberately, with the cost written down, rather than
    # half-applied: a script stored half-decomposed would look decomposed in
    # the database and still be a runnable program, which that module's own
    # docstring names as the outcome worse than not storing it at all.
    "pipeline_fragments",
    "fragment_runtime",
}


def test_no_new_engine_module_becomes_unreachable():
    """A whole module nothing imports is a feature that exists only in the
    file listing."""
    sources = _sources()
    engines = APP / "engines"
    unimported = set()
    for module in sorted(engines.glob("*.py")):
        if module.name == "__init__.py":
            continue
        name = module.stem
        # PARSED, not matched. `deep.py` has
        # `from app.engines import dataset_nature, deep_catalogue` — a
        # multi-name import that no `from app.engines import {name}` substring
        # finds, so `deep_catalogue` read as unreachable while being imported
        # on every deep run. Third time today a text scan lost to a structural
        # one; the AST knows what an import is.
        referenced = any(
            name in _imported_names(text)
            # DYNAMIC DISPATCH stays a string check, because it IS a string:
            # `capabilities.py` routes a family with `module="app.engines.deep"`,
            # resolved at run time, and no import statement exists to parse.
            or f"app.engines.{name}" in text
            for path, text in sources.items() if path != module
        )
        if not referenced:
            unimported.add(name)
    new = unimported - UNIMPORTED_ENGINES
    assert not new, (
        f"engine module(s) nothing imports: {sorted(new)}. Wire it up, delete it, "
        f"or add it to UNIMPORTED_ENGINES with the reason it is allowed to sit there."
    )


def test_the_allowed_list_does_not_outlive_its_entries():
    """NON-VACUITY. An allowance for a module that no longer exists, or that is
    now wired up, is a stale exemption pretending to be coverage."""
    engines = {p.stem for p in (APP / "engines").glob("*.py")}
    gone = UNIMPORTED_ENGINES - engines
    assert not gone, f"allowed unreachable modules that no longer exist: {sorted(gone)}"


def test_the_engines_carry_no_unreferenced_public_function():
    """Measured at ONE when this was written — `acquire.find_and_attach`, a
    "backwards-compatible wrapper" with nothing behind it, now deleted.

    Engines only: an API route handler is reached by its decorator and a schema
    by serialisation, so neither has a caller to find and neither is dead.

    A symbol counts as reached if ANY other app file names it, or any TEST
    does. Excluding tests would flag every public function whose only caller is
    its own module plus its suite — which is most of a well-factored engine,
    and would make this fail on 115 symbols the day it was written. Being
    exercised by a test is evidence a symbol is deliberately public; having
    neither a caller nor a test is the thing worth finding.
    """
    sources = _sources()
    tests = {p: p.read_text(encoding="utf-8", errors="replace")
             for p in sorted(pathlib.Path(__file__).parent.rglob("*.py"))}
    engines = APP / "engines"
    dead = []
    for path in sorted(engines.glob("*.py")):
        if path.name == "__init__.py":
            continue
        try:
            tree = ast.parse(sources[path])
        except SyntaxError:  # pragma: no cover
            continue
        # EVERYTHING, including this file. A symbol used inside its own module —
        # a return type its callers receive, a helper its public function calls —
        # is reached; it is simply not reached by NAME from outside. Excluding
        # the defining file flagged `dataset_combine.Combination` and
        # `aggregate_to_key`, which `combine()` constructs and calls on the line
        # below them. Dead means "appears nowhere but its own definition".
        corpus = "\n".join(list(sources.values()) + list(tests.values()))
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if node.name.startswith("_"):
                continue
            # Once = the `def`/`class` line itself. Anything more is a use.
            if corpus.count(node.name) <= 1:
                dead.append(f"{path.name}::{node.name}")
    assert not dead, (
        f"public engine symbols nothing else references: {sorted(dead)}. "
        "Wire it up or delete it — an uncalled capability is carried by every "
        "review and works right up until someone relies on it."
    )
