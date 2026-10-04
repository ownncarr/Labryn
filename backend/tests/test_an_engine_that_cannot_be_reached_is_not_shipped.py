"""Nothing in `app/` reaches it, so only a person reading code can find it.

`test_reachability.py` already asks whether a public engine symbol is
REFERENCED. It asks with `corpus.count(name) <= 1` over `app/` **plus
`tests/`**, so a symbol passes the moment its own unit test mentions it. That
catches a symbol named literally nowhere. It cannot catch the defect the
2026-09-30 audit found seven times over:

    an engine is built, is correct, is covered by its own suite,
    and no production path calls it

Every one of the seven passed that check on the day it was written. This one
asks the sharper question: **is there a path from something that actually
runs?** Tests are not such a path. An engine reached only by the test that
proves it works is an engine whose only user is its author.

WHAT "REACHED" MEANS HERE, exactly, because the number is worthless otherwise.
A transitive name closure over `app/` alone, seeded at the places control
really enters:

  * every module-level statement in `app/` (imports, constant tables, the
    registries built at import time, a `__main__` block);
  * every DECORATED def -- a route handler, a fixture, a `@property`. What
    calls it is not in this repository and cannot be found by reading it;
  * every method of a class WITH BASES -- `visit_Name` is dispatched by the
    stdlib's own visitor from a table no scan here can see.

From those seeds it follows references into bodies, and a body's references
are resolved THROUGH THE FILE'S IMPORTS rather than by name. That distinction
is the whole measurement and it was not obvious: this repository has two public
functions called `exhausted()`, in different modules. One is called every run
from the orchestrator. The other is the exact function the audit named as
having zero production callers. A name-level scan says both are alive -- it
said so here, in the first version of this file -- because it cannot tell which
module an `exhausted` belongs to. Import resolution can, and does.

WHERE IT IS DELIBERATELY BLIND, so that it under-reports rather than cries
wolf, which is the only failure mode a guard does not survive:

  * an attribute on something it cannot resolve (`obj.fetch()`, `self.fetch()`
    on an inherited method) marks EVERY `fetch` in the tree as reached;
  * a string literal in any `__init__.py` counts as a reference, because that
    is where lazy re-export tables live (`app/engines/__init__.py` maps
    seventeen public names to their modules in strings, and PEP 562 resolves
    them on attribute access);
  * a string literal anywhere else counts only if it names a module, which is
    how `capabilities.py` dispatches a family;
  * modules already exempted whole by `test_reachability.UNIMPORTED_ENGINES`
    are skipped entirely. Their reason is written there, at length. One fact,
    one place.

Measured at the start commit: **1,127 public engine symbols in scope, 41
unreached**.
Sampled ten by hand against the tree; ten had no call site. None of the 41 is
reached from `backend/scripts/`, `evals/` or the `_dab*` runners either, so
"the caller is a human door" is not an explanation available to any of them.

THE RATCHET. The 41 are listed below by NAME, not counted. A count tells you
something broke; a name tells you what, and a count is satisfied by deleting
one dead function while adding another. The list is BACKLOG, not absolution --
the second test refuses to let an entry outlive the symbol or the silence it
records, so wiring one up or deleting it forces the line out.
"""
import ast
import collections
import pathlib

import pytest

from test_reachability import UNIMPORTED_ENGINES

BACKEND = pathlib.Path(__file__).resolve().parents[1]


# ----------------------------------------------------------------------
# THE SCAN
# ----------------------------------------------------------------------
def _files(root: pathlib.Path):
    return [p for p in sorted(root.rglob("*.py")) if "__pycache__" not in p.parts]


def _scan(package: pathlib.Path, *, subpackage: str, skip_modules=frozenset()):
    """Public symbols of `<package>/<subpackage>/*.py` that no production path
    reaches, as `module::symbol` (or `module::Class.method`).

    `package` is the importable root -- `app`'s PARENT -- so module names come
    out dotted and an `import` statement can be matched against them.
    """
    trees, defined, methods_of = {}, {}, {}
    for path in _files(package):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:  # pragma: no cover - a broken tree is another test's job
            continue
        module = ".".join(path.relative_to(package.parent).with_suffix("").parts)
        trees[module] = (path, tree)
        defined[module], methods_of[module] = {}, {}
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defined[module][node.name] = node
            elif isinstance(node, ast.ClassDef):
                defined[module][node.name] = node
                inner = {i.name: i for i in node.body
                         if isinstance(i, (ast.FunctionDef, ast.AsyncFunctionDef))}
                methods_of[module][node.name] = inner
                for name in inner:
                    # A method is reachable by its own leaf name; the class it
                    # sits in is not an exemption, it is a namespace.
                    defined[module].setdefault(name, inner[name])

    by_leaf = collections.defaultdict(set)
    for module, names in defined.items():
        for name in names:
            by_leaf[name].add(module)

    def _aliases(module, tree):
        """local name -> module, and local name -> (module, symbol)."""
        mods, syms = {}, {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name in trees:
                        mods[alias.asname or alias.name.split(".")[-1]] = alias.name
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:  # a relative import still names a real module
                    base = ".".join(module.split(".")[:-node.level]
                                    + ([base] if base else []))
                for alias in node.names:
                    local = alias.asname or alias.name
                    if f"{base}.{alias.name}" in trees:
                        mods[local] = f"{base}.{alias.name}"
                    elif base in trees:
                        syms[local] = (base, alias.name)
        return mods, syms

    aliases = {m: _aliases(m, t) for m, (_, t) in trees.items()}

    def _refs(module, node, klass=None):
        """Every symbol this subtree names. `("*", leaf)` when unresolvable."""
        mods, syms = aliases[module]
        own = methods_of[module].get(klass, {}) if klass else {}
        out = set()
        for n in ast.walk(node):
            if isinstance(n, ast.Attribute):
                value = n.value
                if isinstance(value, ast.Name):
                    if value.id in mods:
                        out.add((mods[value.id], n.attr))
                        continue
                    if value.id in ("self", "cls") and n.attr in own:
                        out.add((module, n.attr))
                        continue
                out.add(("*", n.attr))
            elif isinstance(n, ast.Name):
                if n.id in syms:
                    out.add(syms[n.id])
                elif n.id in mods:
                    out.add((mods[n.id], "<module>"))
                elif n.id in defined.get(module, ()):
                    out.add((module, n.id))
                else:
                    out.add(("*", n.id))
            elif (isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                  and n.func.id == "getattr" and len(n.args) > 1
                  and isinstance(n.args[1], ast.Constant)
                  and isinstance(n.args[1].value, str)):
                out.add(("*", n.args[1].value))
            elif isinstance(n, ast.Constant) and isinstance(n.value, str):
                if n.value in trees:
                    out.add((n.value, "<module>"))
                elif module.endswith("__init__") and n.value.isidentifier():
                    out.add(("*", n.value))
        return out

    def _signature_refs(module, node, klass=None):
        out = set()
        for part in list(node.body) + list(node.decorator_list) + [node.args]:
            out |= _refs(module, part, klass)
        if getattr(node, "returns", None) is not None:
            out |= _refs(module, node.returns, klass)
        return out

    bodies, seed = collections.defaultdict(set), set()
    for module, (_, tree) in trees.items():
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                bodies[(module, node.name)] |= _signature_refs(module, node)
                if node.decorator_list:
                    seed.add((module, node.name))
            elif isinstance(node, ast.ClassDef):
                for part in node.decorator_list + node.bases:
                    bodies[(module, node.name)] |= _refs(module, part)
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        bodies[(module, item.name)] |= _signature_refs(
                            module, item, node.name)
                        if node.bases or item.decorator_list or item.name.startswith("__"):
                            seed.add((module, item.name))
                    else:
                        bodies[(module, node.name)] |= _refs(module, item)
                if node.decorator_list:
                    seed.add((module, node.name))
            else:
                seed |= _refs(module, node)

    reached, work = set(), list(seed)
    while work:
        ref = work.pop()
        if ref in reached:
            continue
        reached.add(ref)
        module, name = ref
        concrete = ([(m, name) for m in by_leaf.get(name, ())] if module == "*"
                    else [ref] if name in defined.get(module, ()) else [])
        for target in concrete + [ref]:
            for nxt in bodies.get(target, ()):
                if nxt not in reached:
                    work.append(nxt)
            reached.add(target)

    prefix = f"{package.name}.{subpackage}."
    unreached = []
    for module, (_, tree) in sorted(trees.items()):
        if not module.startswith(prefix) or module.count(".") != prefix.count("."):
            continue
        short = module.rsplit(".", 1)[-1]
        if short == "__init__" or short in skip_modules:
            continue
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not node.name.startswith("_") and (module, node.name) not in reached:
                    unreached.append(f"{short}::{node.name}")
            elif isinstance(node, ast.ClassDef) and not node.bases:
                if not node.name.startswith("_") and (module, node.name) not in reached:
                    unreached.append(f"{short}::{node.name}")
                for item in node.body:
                    if (isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                            and not item.name.startswith("_")
                            and (module, item.name) not in reached):
                        unreached.append(f"{short}::{node.name}.{item.name}")
    return sorted(unreached)


# ----------------------------------------------------------------------
# THE BACKLOG — 41 symbols, measured at a8e8885, listed so a 42nd is visible
# ----------------------------------------------------------------------
#: Generated ONCE from the scan and then argued, never edited until green. The
#: tag says what was checked, not what was assumed:
#:
#:   AUDITED  named in ROADMAP's ten-weakness audit as built-and-inert.
#:   VERIFIED grepped by hand at a8e8885; no call site in app/, scripts/,
#:            evals/ or the _dab runners. Recorded backlog, not absolution.
#:   SIBLING  its only caller is another entry on this list, so the pair is one
#:            dead cluster and wiring the head of it clears both.
#:
#: TO ADD A LINE you must be able to say which of the three it is, in the
#: commit that adds it. "It has a test" is not a route; that is precisely the
#: excuse that let seven inert engines ship. The honest move for a finished
#: engine whose wiring belongs to someone else's file is the one the ROADMAP
#: already names: the branch written verbatim in your ledger plus a strict
#: xfail that xpasses the day it lands.
BACKLOG = {
    "agent_loop::AgentLoop.switch_model": "VERIFIED",
    "agent_loop::schema_properties": "VERIFIED",
    "browser::BrowserSession.click": "VERIFIED",
    "browser::BrowserSession.wait_for": "VERIFIED",
    "capabilities::CapabilityRegistry.cards": "VERIFIED",
    "conclude::from_adjudication": "AUDITED",
    "conclude::from_attestation": "AUDITED",
    "conclude::from_reproduction": "AUDITED",
    "conclude::from_statistical_test": "AUDITED",
    "conclude::sufficiency": "AUDITED",
    "consent::creates": "VERIFIED",
    "deep::champion_from_report": "VERIFIED",
    "dependency_graph::DependencyGraph.mark_actionable": "VERIFIED",
    "graph::Graph.reaches": "VERIFIED",
    "graph::Graph.subgraph": "SIBLING",
    "knowledge::contradict": "VERIFIED",
    "knowledge::get_claim": "VERIFIED",
    "knowledge::recheck": "VERIFIED",
    "knowledge_graph::KnowledgeGraph.add_claim": "VERIFIED",
    "llm_factory::clear_quarantine": "VERIFIED",
    "memory::forget": "VERIFIED",
    "modes::capability_permitted": "VERIFIED",
    "multivariate::identification_note": "VERIFIED",
    "novelty::compare": "VERIFIED",
    "pipeline_design::suggest_next": "VERIFIED",
    "pipeline_graph::Relationship.is_predictive": "VERIFIED",
    "program::retract": "VERIFIED",
    "program::stopped_working": "VERIFIED",
    "program::trajectory": "VERIFIED",
    "prompt_compiler::Compiled.manifest_text": "VERIFIED",
    "prompt_compiler::slim_band": "VERIFIED",
    "recovery::exhausted": "AUDITED",
    "reproduce::mentions_training": "VERIFIED",
    "retriever::ResearchMemoryRetriever.enrich_keywords": "VERIFIED",
    "retriever::ResearchMemoryRetriever.get_project_history": "VERIFIED",
    "retriever::ResearchMemoryRetriever.search_similar_findings": "VERIFIED",
    "retriever::ResearchMemoryRetriever.sync_project": "VERIFIED",
    "retriever::rebuild": "VERIFIED",
    "run_log::rebuild_index": "VERIFIED",
    # VERIFIED by hand at 26f8c7a: `grep -rn` over `app/`, `scripts/`, `evals/`
    # and the benchmark runners finds no call site. The dataset contract and its
    # required-evidence map are the Scout program's first round and the thing
    # that would call them -- a drafting call, and an acquisition loop that
    # records a `Cell` per cell -- is the NEXT round, deliberately not built
    # here (`ledgers/BUILD_CONTRACT3.md` §6). The wiring branch is written
    # verbatim in that ledger §8 and
    # `test_a_missing_cell_is_named_not_counted.py` carries the strict xfail
    # that xpasses the day it lands.
    "scout_contract::Cell.missing_provenance": "VERIFIED",
    "scout_contract::EvidenceMap": "VERIFIED",
    "scout_contract::required_evidence": "VERIFIED",
    "timeseries::stationarity": "VERIFIED",
    "walkforward::horizon_profile": "VERIFIED",
}


@pytest.fixture(scope="module")
def unreached():
    return _scan(BACKEND / "app", subpackage="engines",
                 skip_modules=UNIMPORTED_ENGINES)


def test_no_new_engine_symbol_is_shipped_with_nothing_to_reach_it(unreached):
    """The ratchet. It names the offender, because a count names nothing."""
    new = sorted(set(unreached) - set(BACKLOG))
    assert not new, (
        f"public engine symbol(s) no production path reaches: {new}. "
        "Nothing in app/ calls it and a test is not a caller -- that is the "
        "shape of all seven engines the 2026-09-30 audit found shipped inert. "
        "Wire it to the route that would use it, delete it, or add it to "
        "BACKLOG with which of the three tags applies and why."
    )


def test_the_backlog_does_not_outlive_what_it_records(unreached):
    """NON-VACUITY, and the reason this is a ratchet rather than a fig leaf.

    An entry for a symbol that has since been wired up, renamed or deleted is
    an exemption standing in front of nothing -- and the bigger the list gets,
    the better it hides the next real one. Clearing a line is part of the work
    of clearing the symbol.
    """
    stale = sorted(set(BACKLOG) - set(unreached))
    assert not stale, (
        f"BACKLOG entries that are no longer unreached: {stale}. The symbol is "
        "wired, renamed or gone; delete the line."
    )


def test_the_scan_is_not_vacuous(unreached):
    """A scan that resolved nothing would report every symbol, and a scan that
    crashed into an empty list would go green forever. Both have happened to
    guards in this suite; neither is distinguishable from health by the two
    tests above alone."""
    assert unreached, "the scan found nothing at all, which means it broke"
    assert len(unreached) < 200, (
        f"the scan reports {len(unreached)} unreached symbols; at that size it "
        "is measuring its own resolution failure, not the tree"
    )


# ----------------------------------------------------------------------
# THE GUARD, RUN AGAINST TREES INVENTED FOR IT
# ----------------------------------------------------------------------
# Two domains sharing no vocabulary, so the check is shown to be about
# reachability and not about anything either domain happens to contain.
_TIDEPOOL = {
    "__init__.py": "",
    "anemone.py": (
        "def barnacle_count(surf):\n"
        "    return len(surf)\n"
        "\n"
        "def tidepool_salinity(surf):\n"      # unreached: nothing calls it
        "    return barnacle_count(surf) / 2\n"
    ),
    "surge.py": (
        "from mock.engines import anemone\n"
        "\n"
        "TALLY = anemone.barnacle_count([1, 2])\n"
    ),
}
_LUTHIER = {
    "__init__.py": "",
    "soundpost.py": (
        "def fretboard_radius(arch):\n"
        "    return arch * 2\n"
        "\n"
        "def purfling_inlay(arch):\n"          # unreached: nothing calls it
        "    return fretboard_radius(arch)\n"
    ),
    "bout.py": (
        "from mock.engines import soundpost\n"
        "\n"
        "SPAN = soundpost.fretboard_radius(3)\n"
    ),
}


def _tree(tmp_path, files, name):
    package = tmp_path / name / "mock"
    (package / "engines").mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    for filename, text in files.items():
        (package / "engines" / filename).write_text(text, encoding="utf-8")
    return package


@pytest.mark.parametrize("files,dead,alive", [
    (_TIDEPOOL, "anemone::tidepool_salinity", "anemone::barnacle_count"),
    (_LUTHIER, "soundpost::purfling_inlay", "soundpost::fretboard_radius"),
])
def test_the_guard_names_a_symbol_nothing_calls_and_spares_one_that_is_called(
    tmp_path, files, dead, alive
):
    """The mutation test, made permanent. It is run on a tree built here rather
    than on `app/` because a guard proved only against the tree it was tuned on
    is a guard tuned until it went green."""
    found = _scan(_tree(tmp_path, files, dead.split("::")[0]), subpackage="engines")
    assert dead in found, f"the guard missed a symbol nothing calls: {found}"
    assert alive not in found, f"the guard flagged a symbol that IS called: {found}"


@pytest.mark.parametrize("files,live,twin", [
    (_TIDEPOOL, "anemone", "barnacle_count"),
    (_LUTHIER, "soundpost", "fretboard_radius"),
])
def test_two_functions_of_one_name_are_told_apart_by_their_module(
    tmp_path, files, live, twin
):
    """THE MEASUREMENT THIS GUARD EXISTS FOR, in miniature.

    `app/engines/discover.py` and `app/engines/recovery.py` both define
    `exhausted()`. One is called every run; the other is the function the audit
    named as having zero production callers. A scan that matches names finds
    both alive -- which is what the first version of this file reported, and
    would have made the whole ratchet a green light over the defect it was
    built to catch.

    So: a second module gains a function of the SAME name that nothing calls.
    The called twin must stay off the list and the uncalled one must land on
    it, which a name-level scan cannot do at all.
    """
    package = _tree(tmp_path, files, f"twin-{live}")
    (package / "engines" / "quarry.py").write_text(
        f"def {twin}(x):\n    return x\n", encoding="utf-8")
    found = _scan(package, subpackage="engines")
    assert f"quarry::{twin}" in found, f"the uncalled twin was missed: {found}"
    assert f"{live}::{twin}" not in found, f"the called twin was flagged: {found}"
