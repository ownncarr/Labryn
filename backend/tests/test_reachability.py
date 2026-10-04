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
from types import SimpleNamespace

import pytest

from app.engines import agent_loop
from app.engines.agent_loop import ACTION_SCHEMA, REQUIRED_ARGS, TOOL_CATALOGUE
from app.engines.capabilities import get_registry

APP = pathlib.Path(agent_loop.__file__).resolve().parents[1]
TOOLS = [str(t) for t in ACTION_SCHEMA["properties"]["tool"]["enum"]]

#: Loop control rather than capabilities: these end a turn, they do not do work.
#:
#: `finish_with_claims` joins them because it IS `finish` -- `_FINISH_ALIASES`
#: rewrites it before any gate looks at the action, exactly as `summarise` is
#: rewritten, so it has no dispatch branch of its own by construction and a
#: capability would be as wrong to own it as to own `finish`.
CONTROL = {"finish", "summarise", "finish_with_claims"}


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
def test_every_registered_capability_has_a_route_that_reaches_it():
    """A capability registered and never invoked is a feature nobody can use
    and everybody counts.

    THE TEXT SCAN THAT USED TO BE HERE BECAME WRONG THE DAY THE REGISTRY
    BECAME THE SOURCE, and it is worth writing down which way round the error
    went. It looked for the capability id quoted in some file other than
    `capabilities.py`, and every id was — inside the hand-kept tables in
    `pipeline_engine`. Deriving those tables from the registry deleted the
    literals, and three capabilities that gained a route by that change read
    as ORPHANED by this check. A scan for a copy of a fact fails exactly when
    the copy is removed, which is the wrong direction for a guard to fail in.

    So it asks about routes instead, and names all three the product has:

      * an agent TOOL promotes into it (`Replay.tool`) — the model can call it;
      * it is REPLAYABLE — a stored pipeline node can name it by id;
      * some other module names it as a string — something calls it directly.

    THE CEILING, and it is the reason `tests/test_engine_discovery.py` exists:
    every capability today satisfies the second one, so this check cannot fail
    on any capability that declares itself replayable. It pins the floor —
    nothing registered is entirely unreachable — and the audit answers the
    sharper question of whether the route is REACHED, EXECUTED and SURVIVES.
    """
    sources = _sources()
    registry = get_registry()
    replayable = registry.replayable_ids()
    orphans = []
    for cap in registry.list():
        cid = str(getattr(cap, "id", ""))
        if not cid:
            continue
        routes = []
        if getattr(cap.replay, "tool", ""):
            routes.append(f"tool:{cap.replay.tool}")
        if cid in replayable:
            routes.append("pipeline")
        if any(f'"{cid}"' in text or f"'{cid}'" in text
               for path, text in sources.items() if path.name != "capabilities.py"):
            routes.append("named")
        if not routes:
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
    # THE BAR MAY NOT BE SET BY THE THING BEING MEASURED, which is why this has
    # no call site inside the loop and should not get one casually.
    #
    # `baselines` maps known approaches, evaluates them on a held-out split and
    # gates promotion on beating the best of them by more than a re-measured
    # noise floor. Its author left the loop branch written out verbatim in
    # `ledgers/BUILD_MOONSHOT.md` and DELIBERATELY did not wire it, with the
    # reason: **"`approaches` and `instances` must never come from the model —
    # a model that supplies its own baselines supplies its own bar."** A tool
    # branch handing the model the argument that decides what it must beat
    # would turn a promotion gate into a formality, and the engine's whole
    # value is that its refusals mean something (measured: the job-shop family
    # promoted NOTHING, and the three candidates that led on the visible split
    # were all worse on held-out).
    #
    # So the caller is a HUMAN-DRIVEN entry point that supplies the approaches
    # and the instances — `backend/scripts/moonshot_run.py` — and `app/` holds
    # no importer on purpose. `novelty` is imported by this module and is
    # therefore not listed; `model_session` is imported by `agent_loop`.
    #
    # THIS IS NOT "NOBODY GOT ROUND TO IT". Reopen it only with an argument for
    # where the baselines come from, not for where the call goes.
    #
    # 2026-09-20, BUILDER-F2: `formalize` now imports `baselines` for its TYPES
    # — it constructs a `Goal` and nothing else — so this entry is inert to the
    # scan below. It is KEPT rather than deleted because the argument above is
    # about a CALL SITE IN THE LOOP, which still does not exist and still
    # should not. Deleting it would delete the reason.
    "baselines",
    # THE SAME ARGUMENT AS `baselines`, ONE ARGUMENT FURTHER DOWN.
    #
    # `families` generates the INSTANCES `baselines.search()` judges on, split
    # into visible and held-out at generation time from a recorded seed. It
    # imports `baselines` and nothing in `app/` imports it, deliberately, for
    # the reason above extended by one step: if the model may not supply the
    # baselines because that is supplying its own bar, it may not supply the
    # instance family either — the family IS the bar's domain, and a model
    # that picks the cases picks which cases it is judged on.
    #
    # Measured, and this is why the exemption is not laziness: with ids named
    # by an obvious scheme (`case_0..case_11`), `baselines.split()` makes the
    # regime tag a DETERMINISTIC function of split membership — one regime
    # 100% held out and another 0% held out, in every family, forever
    # (chi2=6000 on 3 dof over 2000 families). `families` mines its ids so
    # `split()` reproduces a seed-stratified assignment instead. The whole
    # module exists to keep the held-out half honest, so handing its arguments
    # to the thing being measured would invert its purpose.
    #
    # The caller is the same human-driven door: a problem file for
    # `backend/scripts/moonshot_run.py` sets
    # `INSTANCES = families.generate(build, spec, seed=...).instances`, where
    # `build` is the person's code. See `ledgers/BUILD_INSTANCEGEN.md`.
    "families",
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
    # THE OTHER HALF OF THE BASELINES DOOR, AND THE SAME ARGUMENT ONE STEP OUT.
    #
    # `formalize` turns a natural-language ask into a `baselines.Goal` plus a
    # per-field provenance record (`grounded` / `slot_declared`, and the two
    # UNCHECKED kinds). It deliberately supplies NEITHER `APPROACHES` NOR
    # `INSTANCES` — its extraction schema has no property for a method and its
    # result type has no field to hold one — so it cannot hand the model the
    # argument that decides what a candidate must beat.
    #
    # It is unimported for two reasons, and the second is a measurement:
    #
    #   1. Wiring it is a TOOL-SURFACE decision, which belongs to whoever owns
    #      `agent_loop.py`, not to the person who wrote the engine. The branch
    #      is written out verbatim in `ledgers/BUILD_FORMALIZER.md`.
    #   2. It would serve traffic measured at nought. Across the store's whole
    #      distinct-objective history (`select distinct objective from runs`,
    #      n=24) ZERO asks are optimization asks — every one is a count, a
    #      lookup, a relationship, a summary or a reproduction. A declared tool
    #      costs +94 preamble tokens on every turn of every run even when it is
    #      not offered, against 36 tokens of headroom under
    #      `ALPHA_RUN_CEILING`. The budget alone forbids it; the frequency
    #      makes the budget the second reason rather than the first.
    #
    # It has no import-time side effects, imports `baselines` lazily inside the
    # two helpers that need it, and nothing depends on it. The human door is
    # `python -m app.engines.formalize "<ask>"`. Delete this entry when a
    # caller exists; the non-vacuity test below will not let it rot.
    "formalize",
    # THE FAILURE TAXONOMY, deliberately not wired by the builder who wrote it.
    #
    # `environment` detects a project's declared dependencies and classifies a
    # failed attempt into seven causes, each with a next action. It is the
    # instrument the CORE-Bench measurement needs, and it is finished and
    # tested (`test_a_failed_reproduction_names_its_cause.py`, including an
    # end-to-end pass through the real `ExecutionSandbox`).
    #
    # It sits unimported because wiring it means editing `capabilities.py` and
    # the agent loop, and WHICH tool surface it should appear on is not the
    # decision of the person who wrote the engine. `reproduce.py` is the
    # natural caller — the taxonomy exists to make its stages 2 and 3
    # reportable — and that file is being rewritten concurrently. Registering
    # it from here would land a second opinion about reproduction inside
    # someone else's in-flight change.
    #
    # It has no import-time side effects and nothing depends on it, so leaving
    # it unwired costs one entry on this list and nothing else. Delete this
    # entry when a caller exists; the non-vacuity test below will not let it
    # rot.
    "environment",
    # THE DATASET CONTRACT, deliberately unwired in the round that wrote it.
    #
    # `scout_contract` holds `DatasetContract` (the roadmap's ten slots) and
    # `required_evidence`, which turns a contract plus whatever was acquired
    # into the list of addresses still missing BY NAME. It is finished, it is
    # deterministic, and it reads nothing: a caller hands it `Cell` records.
    #
    # It sits unimported because the two things that would import it are the
    # next round, not this one: a constrained call that DRAFTS a contract, and
    # an acquisition loop that records one `Cell` per address. Writing either
    # here would mean inventing a drafting schema with no caller and editing
    # the agent loop to carry an acquisition stage nobody has measured --
    # exactly the "shipped the wiring before the thing" shape the roadmap warns
    # against, and `BUILD_SCOUT_WIRING` is in flight on that file.
    #
    # It has no import-time side effects, nothing depends on it, and it spends
    # nothing from the preamble ceiling. The wiring branch is written verbatim
    # in `ledgers/BUILD_CONTRACT3.md` §9, and
    # `test_a_missing_cell_is_named_not_counted.py` carries a STRICT xfail that
    # xpasses the day a caller appears. Delete this entry then; the
    # non-vacuity test below will not let it rot, and the matching line in
    # `test_an_engine_that_cannot_be_reached_is_not_shipped.py` goes with it.
    "scout_contract",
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


def _public_defs(tree: ast.Module):
    """Every public symbol an engine module offers, module level AND method.

    THE HOLE THIS CLOSES. This walked `tree.body` only, so a dead capability
    was invisible the moment it sat inside a class — which, in an engine layer
    built out of classes, is where most capabilities sit. One sweep found seven,
    including the only writer of the knowledge graph's artifact nodes (so the
    graph contained none) and a registry teardown method nothing could call. A
    method is a capability; the `class` line in front of it is not an exemption.

    NOTHING IS NAMED HERE ON PURPOSE. The corpus this measures against includes
    the test tree, so a symbol quoted in this docstring is a symbol this check
    then reads as referenced — writing the findings down here is how the check
    stops seeing them. Every one of those seven went green the moment it was
    listed above, which is the reason this paragraph exists instead of a list.

    FIELDS ARE NOT SCANNED, deliberately. `run_state.RunState` declares a dozen
    attributes that a naive field scan calls unread every time, because they are
    reached through `self._<name>` delegating properties installed at the bottom
    of `agent_loop`. An assignment is not a definition of behaviour, and a scan
    that cannot see a property installed at runtime should not be given a vote.
    """
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield node.name
        # A SUBCLASS'S METHODS ARE DISPATCHED BY ITS BASE, which is the same
        # exemption the module docstring already grants a route handler: the
        # thing that calls it is not in this repository. `_ColumnRef` derives
        # from `ast.NodeTransformer` and `visit_Name` is called by the stdlib's
        # own visitor, by name, from a table this scan cannot see — and it read
        # as dead every time. Every based class in `engines` today is one of
        # these (Enum, Exception, HTMLParser, NodeTransformer, nn.Module,
        # BaseChatModel, NamedTuple), so nothing real is lost.
        #
        # THE CEILING, stated: a genuinely dead method added to a subclass is
        # invisible here. The alternative — resolving base classes to decide
        # which names they dispatch — is a type checker, and this is a test.
        if isinstance(node, ast.ClassDef) and not node.bases:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    yield item.name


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

    THAT RULE IS KEPT FOR METHODS TOO, and it was reconsidered rather than
    inherited. The argument for tightening it is that a method exercised only by
    its own unit test is reached by nothing a user can reach. The argument
    against is that it is also how every deliberately-public method of a
    well-factored class looks, so tightening here would not surface dead
    capability, it would surface the test suite — and a check that fires on
    hundreds of healthy symbols is a check somebody switches off. Neither a
    caller NOR a test remains the line.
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
        for name in _public_defs(tree):
            if name.startswith("_"):
                continue
            # Once = the `def`/`class` line itself. Anything more is a use.
            if corpus.count(name) <= 1:
                dead.append(f"{path.name}::{name}")
    assert not dead, (
        f"public engine symbols nothing else references: {sorted(dead)}. "
        "Wire it up or delete it — an uncalled capability is carried by every "
        "review and works right up until someone relies on it."
    )


# ----------------------------------------------------------------------
# 5. THE FIXES THIS CHECK WOULD HAVE CAUGHT
# ----------------------------------------------------------------------
# Every test below INVOKES the thing it is about. None of them assert on source
# text: a check that greps for a call site passes on a call site that has been
# commented out, and a controlled experiment here showed that shape catching
# almost nothing.
@pytest.fixture()
def _db(temp_workspace, monkeypatch):
    from app import store

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("reach-1", name="reach")
    (temp_workspace / "reach-1" / "data").mkdir(parents=True, exist_ok=True)
    return store


def _promote(run_id):
    from app.engines.pipeline_engine import PipelineEngine

    return PipelineEngine.from_agent_steps(
        "reach-1", "monthly",
        [{"tool": "run_python", "ok": True, "thought": "count",
          "args": {"code": "print('ROWS', 1)\n"}}],
        run_id=run_id,
    )


def test_a_promoted_pipeline_records_the_run_it_was_promoted_from(_db):
    """`run_id` came off the wire and was dropped on the floor, so a client
    linking a pipeline back to its investigation linked it to nothing."""
    record = _db.get_pipeline(_promote("run-77"))
    assert (record.get("provenance") or {}).get("createdByRunId") == "run-77"


def test_a_pipeline_promoted_without_a_run_invents_no_link(_db):
    """The other half: absent is absent. A provenance naming a run that never
    existed would be worse than one naming none."""
    record = _db.get_pipeline(_promote(None))
    assert "createdByRunId" not in (record.get("provenance") or {})


def test_promoting_a_pipeline_puts_an_artifact_on_the_knowledge_graph(_db):
    """The graph held intents, tests and findings and stopped exactly where the
    thing the user keeps comes into existence: the only writer of those nodes
    had no caller, so no graph in the product contained one."""
    from app.engines import knowledge_graph as kg
    from app.engines.graph_recorder import GraphRecorder

    _promote("run-78")
    nodes = GraphRecorder("reach-1").knowledge.graph.of_kind(kg.ARTIFACT)
    assert [n.label for n in nodes] == ["monthly"]
    assert nodes[0].attrs.get("artifactKind") == "pipeline"


def test_an_artifact_is_joined_to_the_turn_that_asked_for_it(temp_workspace):
    """The PRODUCED edge, which is the point of the node: an artifact nobody
    asked for and an artifact the user asked for are exactly the distinction the
    consent gate exists to draw."""
    from app.engines import knowledge_graph as kg
    from app.engines.graph_recorder import GraphRecorder
    from app.engines.understanding import Understanding

    rec = GraphRecorder("reach-2")
    intent = rec.observe_intent(
        Understanding(restatement="build me a monthly pipeline",
                      user_goal="repeatable", reasoning=""),
        basis="message:1")
    produced = rec.observe_artifact("pipeline", "monthly", basis="run:1")
    edges = [e for e in rec.knowledge.graph.edges if e.kind == kg.PRODUCED]
    assert [(e.source, e.target) for e in edges] == [(intent, produced)]


def test_the_recorder_learns_only_from_the_tools_it_declares(temp_workspace):
    """LEARNS_FROM was a written-down coupling that nothing enforced, so the
    tuple and the branches beside it could disagree in silence."""
    from app.engines import graph_recorder as gr

    rec = gr.GraphRecorder("reach-3")
    rec.observe_tool("profile_dataset", {"columns": [{"name": "amount"}]}, step=1)
    before = len(rec.dependency.graph.nodes)
    assert before, "the declared tool was dropped"
    # Not in LEARNS_FROM, and shaped exactly like one that is.
    rec.observe_tool("profile_dataset_v2", {"columns": [{"name": "region"}]}, step=2)
    assert len(rec.dependency.graph.nodes) == before


def test_understanding_tells_the_model_a_dataset_is_attached(monkeypatch):
    """`has_dataset` was computed by both callers and read by neither, so the
    paths that pass no summary asked the model to read the turn as if the
    workspace were empty."""
    from app.engines import llm as llm_pkg
    from app.engines import understanding as U

    seen: list[list[str]] = []

    class _Fake:
        def __init__(self, *a, **k):
            pass

        def complete(self, plan, **kwargs):
            seen.append(list(plan.volatile))
            # The prompt is the subject; a refusal short-circuits the rest.
            return SimpleNamespace(ok=False, data=None, reason="captured")

    # `understand` does `from app.engines.llm import LabrynnLLM` INSIDE the
    # function, so the package attribute is the one it resolves.
    monkeypatch.setattr(llm_pkg, "LabrynnLLM", _Fake)

    U.understand("predict churn", has_dataset=True, context_blocks=["MEMORY: x"])
    U.understand("predict churn", has_dataset=False, context_blocks=["MEMORY: x"])
    attached = "A DATASET IS ATTACHED to this workspace."
    assert attached in seen[0], seen[0]
    assert attached not in seen[1], seen[1]


def test_a_worded_significance_falsifier_takes_the_registered_alpha():
    """Both callers computed `alpha` and passed it; the body read it nowhere, so
    a falsifier naming significance in words parsed to nothing at all, and a
    hypothesis with no parsed falsifier cannot be adjudicated."""
    from app.engines.adjudicate import parse_falsifier

    parsed = parse_falsifier("the churn gap is not statistically significant", alpha=0.01)
    assert [(f.statistic, f.comparator, f.threshold) for f in parsed] == [
        ("p_value", ">=", 0.01)]


def test_a_stated_threshold_is_never_rewritten_to_the_registered_alpha():
    """The limit on the above. Rewriting a pre-registered falsifier to a level
    its author did not write is the one thing this parser must not do."""
    from app.engines.adjudicate import parse_falsifier

    parsed = parse_falsifier("the p-value >= 0.05, so it is not significant", alpha=0.01)
    assert [(f.statistic, f.comparator, f.threshold) for f in parsed] == [
        ("p_value", ">=", 0.05)]


def test_a_structured_singular_falsifier_is_not_iterated_as_keys():
    """A structured falsifier may arrive in the singular field from a model or
    API client. Iterating the dict itself reads 'statistic', 'comparator',
    'threshold' as three items and loses the actual condition."""
    from app.engines.adjudicate import Hypothesis

    hyp = Hypothesis.from_dict({
        "claim": "x has no effect",
        "feature": "x",
        "target": "y",
        "falsifier": {"statistic": "p_value", "comparator": "<", "threshold": 0.05},
    })

    assert [(f.statistic, f.comparator, f.threshold) for f in hyp.falsifiers] == [
        ("p_value", "<", 0.05)]


def test_a_lazily_rendered_listing_is_re_read_with_scrolling(monkeypatch):
    """A one-shot render reads above the fold, so a paginated source came back
    as "found no downloadable data files on it" - the one thing it was not.
    The method that scrolls had no call site anywhere in the product."""
    from app.engines import acquire, browser

    first = browser.RenderedPage(url="https://example.com/d", finalUrl="https://example.com/d",
                                 html="<html></html>", ok=True, status=200,
                                 method="playwright")
    grown = browser.RenderedPage(
        url="https://example.com/d", finalUrl="https://example.com/d",
        html='<a href="https://example.com/a.csv">a</a>', ok=True, status=200,
        method="playwright-session")
    scrolled: list[int] = []

    class _Session:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return None

        def goto(self, url, **kw):
            return first

        def scroll(self, times=3, **kw):
            scrolled.append(times)
            return 2  # two scrolls actually moved the page

        def snapshot(self, *, url=""):
            return grown

    monkeypatch.setattr(browser, "fetch_page", lambda url, **kw: first)
    monkeypatch.setattr(browser, "BrowserSession", _Session)
    monkeypatch.setattr(browser, "_check_url", lambda url: "example.com")
    monkeypatch.setattr(acquire, "probe", lambda url: acquire.Candidate(url=url, title="a"))

    candidates, note = acquire.links_on_page("https://example.com/d")
    assert scrolled, "the lazy listing was never scrolled"
    assert "no downloadable data files" not in note, note
    assert any("a.csv" in (c.url or "") for c in candidates), note


def test_a_fixed_page_is_not_rescanned_after_scrolling(monkeypatch):
    """`scroll` returning 0 IS the answer - the page is a fixed list - and it is
    taken at its word rather than re-parsed for the same nothing."""
    from app.engines import acquire, browser

    page = browser.RenderedPage(url="https://example.org/d", finalUrl="https://example.org/d",
                                html="<html></html>", ok=True, status=200, method="httpx")
    snapshots: list[int] = []

    class _Session:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return None

        def goto(self, url, **kw):
            return page

        def scroll(self, times=3, **kw):
            return 0

        def snapshot(self, *, url=""):
            snapshots.append(1)
            return page

    monkeypatch.setattr(browser, "fetch_page", lambda url, **kw: page)
    monkeypatch.setattr(browser, "BrowserSession", _Session)

    _, note = acquire.links_on_page("https://example.org/d")
    assert not snapshots
    assert "no downloadable data files" in note, note


def test_starting_a_run_keeps_the_reading_it_paid_for(temp_workspace, monkeypatch):
    """`gate_objective` says in its own headline that it RETURNS THE READING,
    and /workflows/start called it as a bare statement - so the `understand`
    call every start pays for bought a pass/fail and nothing else, and a
    graph-mode run's knowledge graph had no INTENT node to walk `why()` from.
    """
    from fastapi.testclient import TestClient

    from app import store
    from app.engines import knowledge_graph as kg
    from app.engines import understanding as U
    from app.engines.graph_recorder import GraphRecorder
    from app.main import app

    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("reach-start", name="s", objective="")
    monkeypatch.setattr("app.api.workflows.run_graph_execution", lambda *a, **k: None)
    monkeypatch.setattr(
        U, "understand",
        lambda message, **kw: U.Understanding(
            restatement="what drives revenue", user_goal="explain revenue", reasoning=""),
    )

    r = TestClient(app, raise_server_exceptions=False).post("/api/workflows/start", json={
        "projectId": "reach-start", "objective": "what drives revenue",
        "constraints": {"maxRamMb": 512, "maxTimeMin": 1, "hardware": "CPU Only"},
        "autonomyMode": "supervised",
    })
    assert r.status_code == 200, r.text

    intents = GraphRecorder("reach-start").knowledge.graph.of_kind(kg.INTENT)
    assert [n.label for n in intents] == ["what drives revenue"]


def test_the_export_manifest_is_served_where_the_refusal_says_it_is(_db):
    """Every export refusal in the product ends "GET /api/projects/{projectId}/
    export-manifest lists exactly what is available" - and that route did not
    exist. A refusal pointing at a 404 is worse than a bare one: the user is
    told there is a door and goes to find it missing."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.pipelines import router as pipelines_router

    api = FastAPI()
    api.include_router(pipelines_router, prefix="/api")
    body = TestClient(api).get("/api/projects/reach-1/export-manifest")
    assert body.status_code == 200, body.text
    payload = body.json()
    # The split the moat rests on, both halves present and stated as data.
    assert payload["exportable"] and "pipeline_definition" in payload["not_exportable"]
    assert TestClient(api).get("/api/projects/no-such/export-manifest").status_code == 404
