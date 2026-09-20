"""A TYPED EVIDENCE CONTRACT MUST BE FED BY THE LIVE PATH, NOT ONLY BY ITS TESTS.

WHY THIS IS NOT ALREADY COVERED, AND THE COVERAGE IS GREEN OVER THE HOLE
-----------------------------------------------------------------------
Three audits already ask a reachability question and none of them asks this one.

* ``tests/test_reachability.py::test_the_engines_carry_no_unreferenced_public_
  function`` counts a symbol as reached if **any test names it**, and argues that
  line in its own docstring on purpose: excluding tests would fire on ~115 healthy
  symbols and a check that cries wolf gets switched off. That is the right rule
  for finding DEAD CODE. It is the wrong rule for finding PRODUCT DEBT, and it is
  green today over five finished, tested conclusion builders that no running
  Labrynn can reach.
* ``tests/test_engine_discovery.py`` asks its four questions **per capability**.
  ``conclude`` has no capability, so it has no row — the exact hole BUILDER-R2
  recorded when a field run fell through the per-capability audit.
* ``test_reachability.UNIMPORTED_ENGINES`` works at MODULE granularity.
  ``conclude`` is imported, twice. The module is reached; four of its five
  constructors are not.

So the question this file asks is narrower than "is anything dead" and wider than
"is this capability wired": **for a typed contract that a reader already accepts,
is every declared kind of it produced by something on the live path?**

THE INVARIANT, WITHOUT THIS MODULE'S NOUNS
------------------------------------------
A type whose members are declared in an enum, and whose constructors follow that
enum by name, advertises a contract as wide as the enum. If only some of those
constructors are ever called, the contract is advertised wider than it is fed,
and the reader downstream renders a subset it cannot name. `partial_report`
labels every item it emits ``f"conclude.from_{c.kind.value}"`` — the convention is
already load-bearing in a second file — and accepts ``Sequence[Conclusion]``,
while the only production call site hands it none.

WHAT THIS FILE REFUSES TO DO
----------------------------
It does not wire anything. `conclude.py`, `agent_loop.py` and `partial_report.py`
are all held by other builders this round. It records four decisions as
exemptions with the condition that removes each one, and it fails the day a
decision is reversed in either direction:

  * a NEW kind added with no producer                      -> fails
  * an exempted kind that someone WIRES UP                 -> fails (stale)
  * an exempted kind that is DELETED                       -> fails (stale)
  * ``from_robustness`` unwired from `agent_loop`          -> fails (new unfed)

THE CEILING, STATED SO NOBODY TRUSTS IT TOO FAR
-----------------------------------------------
"Called somewhere in ``app/``" is not "called on a run that a user sees". A call
site inside a branch nothing takes counts as fed here. This check can say a
contract is UNFED and can never say it is USED — the assertion is one-sided for
the same reason `test_engine_discovery._raised_error_classes` is.

A producer reached only through ``getattr``/``importlib`` by a name this file
cannot see would read as unfed. Two such mechanisms exist in ``app/`` today
(``capabilities._Family.module`` and ``context.CONSUMERS``) and neither touches a
conclusion builder; if a third appears, it belongs in ``_EXEMPT`` with that as its
reason.
"""
import ast
import pathlib

import pytest

APP = pathlib.Path(__file__).resolve().parents[1] / "app"

#: The contract under audit, as three facts rather than a hardcoded list of
#: names: the module, the enum that declares its kinds, and the prefix its
#: constructors are named with. Adding a sixth kind changes nothing here.
CONTRACT = ("app.engines.conclude", "ConclusionKind", "from_")

#: KINDS DELIBERATELY LEFT WITHOUT A PRODUCER, each with the condition that
#: deletes the entry. Same shape, and the same non-vacuity contract, as
#: `capabilities.UNPROMOTABLE_TOOLS` and `test_reachability.UNIMPORTED_ENGINES`:
#: "we forgot" and "we decided" must not be the same number.
#:
#: ALL FOUR ARE **EXPOSE**, NOT RETIRE. The discriminator is in
#: `ledgers/BUILD_LIFECYCLE.md` Part II and it is the same two questions for
#: each: does something upstream produce this builder's input, and does a reader
#: downstream accept its output. For all four the answer is yes and yes —
#: `partial_report.build` already takes `Sequence[Conclusion]`, and the inputs are
#: produced by capabilities that ran in the measured corpora. What is missing is
#: the line that joins them, and that line lives in files this round does not own.
_EXEMPT = {
    "statistical_test": (
        "EXPOSE. Its input is a statistical test result dict, which `hypothesis_test` "
        "produces — 16 calls across the 52-row qa_log corpus, and `test_hypothesis` is "
        "in the offered tool set on every dataset turn. The reader exists too: "
        "`partial_report.build(conclusions=...)`. Nothing upstream or downstream is "
        "missing; only the call. Delete this entry when `app/` constructs one."
    ),
    "reproduction": (
        "EXPOSE. Its input is a claim plus an attempt from `reproduce`, which is a "
        "registered capability with a tool (`reproduce`) and a route. The engine was "
        "invoked zero times in the run-graph corpus, which is a SELECTION fact about "
        "runs and not a statement that the conclusion builder is unnecessary — a "
        "reproduction that does happen still cannot state its verdict to the reader. "
        "Delete this entry when `app/` constructs one."
    ),
    "attestation": (
        "EXPOSE. Its input is a run-graph attestation, which every run now writes and "
        "which the `artifact` tool and `GET /api/artifacts` both already serve. "
        "BUILD_REACH recorded the remaining half of this in its own words: the record "
        "is reachable and a figure read off it is still ungrounded, because no "
        "EvidenceKind covers a registry attestation. This kind is that gap, seen from "
        "the conclusion side. Delete this entry when `app/` constructs one."
    ),
    "adjudication": (
        "EXPOSE. Its input is an `adjudicate` result, and `adjudicate` is imported by "
        "`agent_loop`, `antihallucination` and `program` — the verdict is computed on "
        "the live path and then used to branch. This is the codebase's most repeated "
        "defect class in its purest form: the fact is computed and discarded before "
        "the reader sees it. Delete this entry when `app/` constructs one."
    ),
}


# ======================================================================
# THE DETECTOR — structural, and it knows nothing about this project
# ======================================================================
def _module_name(path: pathlib.Path, root: pathlib.Path, package: str) -> str:
    rel = path.relative_to(root).with_suffix("")
    parts = [package, *rel.parts]
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _called_names(source: str, me: str, targets: set[str]) -> set[str]:
    """Which functions of `targets` this ONE file calls, through its own aliases.

    STRUCTURAL, NOT A GREP, for the reason `test_engine_discovery` records: a
    substring match on `describe(` reported a run-graph read reachable at a
    commit where nothing could reach it. A comment or a docstring cannot
    contribute a call here, and `cfg.from_x()` cannot be mistaken for
    `conclude.from_x()`.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:  # pragma: no cover - a broken file is not a call site
        return set()
    alias: dict[str, str] = {}   # local name -> target module
    direct: dict[str, tuple[str, str]] = {}  # bare name -> (module, attr)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name in targets:
                    alias[a.asname or a.name.split(".")[0]] = a.name
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                base = ".".join(me.split(".")[: -node.level]
                                + ([node.module] if node.module else []))
            if base in targets:
                for a in node.names:
                    direct[a.asname or a.name] = (base, a.name)
            else:
                for a in node.names:
                    if f"{base}.{a.name}" in targets:
                        alias[a.asname or a.name] = f"{base}.{a.name}"
    found: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        if (isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name)
                and alias.get(fn.value.id) not in (None, me)):
            found.add(fn.attr)
        elif isinstance(fn, ast.Name) and fn.id in direct and direct[fn.id][0] != me:
            found.add(direct[fn.id][1])
    return found


def unfed_kinds(root: pathlib.Path, package: str, module: str,
                enum_name: str, prefix: str) -> list[str]:
    """Enum members of `module.enum_name` whose `prefix<member>` nothing calls.

    `root`/`package` are the source tree to search. The defining module is
    excluded from the search: a constructor a module calls on itself is not a
    producer on anyone else's path.
    """
    sources = {_module_name(p, root, package): p.read_text(encoding="utf-8",
                                                           errors="replace")
               for p in sorted(root.rglob("*.py"))
               if "__pycache__" not in p.parts}
    if module not in sources:
        raise AssertionError(f"{module} is not in {root}")
    kinds: list[str] = []
    for node in ast.walk(ast.parse(sources[module])):
        if isinstance(node, ast.ClassDef) and node.name == enum_name:
            for item in node.body:
                if (isinstance(item, ast.Assign) and isinstance(item.value, ast.Constant)
                        and isinstance(item.value.value, str)):
                    kinds.append(item.value.value)
    assert kinds, f"{module}.{enum_name} declares no members; the contract is empty"
    called: set[str] = set()
    for name, text in sources.items():
        if name == module:
            continue
        called |= _called_names(text, name, {module})
    return [k for k in kinds if f"{prefix}{k}" not in called]


# ======================================================================
# GATE 2 — THE SAME DETECTOR, TWO DOMAINS THAT SHARE NO VOCABULARY
# ======================================================================
#: Same semantics, different nouns, no word in common: a harbour that keeps a
#: channel navigable, and a workshop that shapes hats. Passing on one and failing
#: on the other would mean the detector learned a domain rather than an
#: operation.
_DOMAINS = {
    "dredging": {
        "enum": "SurveyKind",
        "prefix": "from_",
        "kinds": {"silt_depth": True, "berth_clearance": True, "tide_window": False},
        "consumer": "channel_notice",
    },
    "millinery": {
        "enum": "FittingKind",
        "prefix": "record_",
        "kinds": {"crown_height": True, "brim_curve": False, "felt_shrinkage": False},
        "consumer": "block_ticket",
    },
}


def _write_domain(tmp_path: pathlib.Path, name: str, spec: dict) -> pathlib.Path:
    """A miniature package: one contract module, one consumer that calls SOME of
    its constructors, and one module that imports the contract but calls nothing.
    """
    root = tmp_path / name / "pkg"
    (root / "parts").mkdir(parents=True)
    (root / "__init__.py").write_text("", encoding="utf-8")
    (root / "parts" / "__init__.py").write_text("", encoding="utf-8")

    members = "\n".join(f"    {k.upper()} = {k!r}" for k in spec["kinds"])
    builders = "\n".join(
        f"def {spec['prefix']}{k}(raw):\n    return {{'kind': {k!r}, 'raw': raw}}\n"
        for k in spec["kinds"])
    (root / "parts" / "contract.py").write_text(
        f"class {spec['enum']}(str):\n{members}\n\n\n{builders}", encoding="utf-8")

    fed = [k for k, ok in spec["kinds"].items() if ok]
    calls = "\n".join(f"    out.append(c.{spec['prefix']}{k}(raw))" for k in fed)
    (root / "parts" / f"{spec['consumer']}.py").write_text(
        "from pkg.parts import contract as c\n\n\n"
        "def emit(raw):\n    out = []\n" + calls + "\n    return out\n",
        encoding="utf-8")

    # THE DECOY, and it is the half that makes this a test rather than a demo.
    # It imports the contract, names every builder in a COMMENT, and calls none
    # of them. An import must not count as feeding a kind (or every contract
    # reads as fully fed) and neither must a comment (which is how the run
    # graph's `describe` was reported reachable at a commit where nothing could
    # reach it).
    named_in_prose = "\n".join(f"#: see c.{spec['prefix']}{k}(raw)" for k in spec["kinds"])
    (root / "parts" / "decoy.py").write_text(
        "from pkg.parts import contract as c\n\n\n"
        f"{named_in_prose}\nALL = c.{spec['enum']}\n", encoding="utf-8")
    return root


@pytest.mark.parametrize("domain", sorted(_DOMAINS))
def test_the_detector_names_the_unfed_kinds_in_a_domain_it_has_never_seen(
        tmp_path, domain):
    spec = _DOMAINS[domain]
    root = _write_domain(tmp_path, domain, spec)
    expected = sorted(k for k, ok in spec["kinds"].items() if not ok)
    assert unfed_kinds(root, "pkg", "pkg.parts.contract",
                       spec["enum"], spec["prefix"]) == expected


@pytest.mark.parametrize("domain", sorted(_DOMAINS))
def test_wiring_one_more_kind_removes_it_from_the_report(tmp_path, domain):
    """The detector must go GREENER when a producer appears, or it is measuring
    the file listing rather than the wiring."""
    spec = dict(_DOMAINS[domain])
    root = _write_domain(tmp_path, domain, spec)
    unfed = unfed_kinds(root, "pkg", "pkg.parts.contract", spec["enum"], spec["prefix"])
    newly = unfed[0]
    (root / "parts" / "late.py").write_text(
        "from pkg.parts import contract as c\n\n\n"
        f"def run(raw):\n    return c.{spec['prefix']}{newly}(raw)\n", encoding="utf-8")
    assert unfed_kinds(root, "pkg", "pkg.parts.contract",
                       spec["enum"], spec["prefix"]) == unfed[1:]


# ======================================================================
# THE REAL TREE
# ======================================================================
def test_every_conclusion_kind_is_produced_somewhere_on_the_live_path():
    module, enum_name, prefix = CONTRACT
    unfed = unfed_kinds(APP, "app", module, enum_name, prefix)
    undeclared = sorted(set(unfed) - set(_EXEMPT))
    assert not undeclared, (
        f"{module}.{enum_name} declares kind(s) nothing in app/ produces: "
        f"{undeclared}. A reader that accepts this contract will never see them. "
        f"Wire a producer, or add the kind to _EXEMPT with the condition that "
        f"removes the entry."
    )


def test_an_exemption_does_not_outlive_the_decision_it_records():
    """NON-VACUITY, in both directions. An exemption for a kind that is now fed is
    a stale decision pretending to be coverage; one for a kind that no longer
    exists is an excuse with nothing behind it."""
    module, enum_name, prefix = CONTRACT
    unfed = set(unfed_kinds(APP, "app", module, enum_name, prefix))
    stale = sorted(set(_EXEMPT) - unfed)
    assert not stale, (
        f"exemption(s) naming a kind that is no longer unfed, or no longer exists: "
        f"{stale}. Delete the entry — the decision it records has been made."
    )


def test_a_refusal_is_argued_and_not_merely_listed():
    """Twenty words, the same bar `test_engine_discovery` holds
    `UNPROMOTABLE_TOOLS` to. A one-line exemption is an omission with a comma."""
    thin = sorted(k for k, why in _EXEMPT.items() if len(why.split()) < 20)
    assert not thin, f"exemptions with no argument behind them: {thin}"
