"""Decompose a script into fragments that cannot run outside Labrynn.

Why this module exists
----------------------
`pipeline_engine` already refuses to hand a pipeline over: a pipeline is stored
as a sequence of capability invocations, not as a file, and `export_manifest`
draws the line at "your data leaves, the runtime does not". That is a POLICY
boundary, and it holds only as long as every door implementing it holds.

But one replayable capability -- `sandbox_execute_python` -- carries a `code`
argument, and what the agent writes into it is an ordinary self-sufficient
program::

    import pandas as pd
    df = pd.read_csv(DATASET_PATH)
    r = df['tickets'].corr(df['churn'])
    print(f"corr = {r}")

Read that out of a database row, substitute a filename, and it runs anywhere.
So the biggest step of a pipeline was protected by the doors around it rather
than by anything about its own shape -- and this codebase's recurring defect is
exactly that: a guard placed at the instance altitude instead of the class one.

What a fragment is
------------------
A fragment is ONE top-level statement, stripped of everything that made the
script self-sufficient:

* **No imports.** They are hoisted out and recorded as `needs`. The runtime
  supplies the module objects; the fragment's own source contains no `import`.
* **No I/O.** A fragment may not read or write a file. Its inputs arrive as
  `requires` -- names the runtime binds into the namespace before it runs --
  and its outputs leave as `provides`, names the runtime harvests afterwards.
  Loading the dataset stops being a step's job and becomes the RUNTIME's.
* **No context.** It is stage k of n, and it names neither the file it came
  from nor the question it answers.

The result of extracting one is `resid = y - fitted.predict(X)`: no `y`, no
`X`, no `fitted`, no imports, no I/O, and no statement of which of nine stages
it was. Reassembling that into a working program is not reading a file, it is
rewriting the analysis -- which is the line the product draws.

The honest ceiling
------------------
This makes an extracted pipeline USELESS, not unreadable. A determined reader
with every fragment and enough patience can still work out what the analysis
did and write their own. Nothing short of not storing the text at all changes
that, and not storing it would break replay. The claim this module supports is
"you cannot lift it out and run it", not "you cannot understand it".

Second ceiling: decomposition can REFUSE but never lie. A script whose stages
this module cannot separate safely is rejected at promotion time with its
reason, exactly as `PipelineStep.validate` rejects an unbindable path. A
half-decomposed script silently stored whole is the failure mode to avoid -- it
would look decomposed in the database and still be a runnable program.
"""
from __future__ import annotations

import ast
import builtins
from dataclasses import dataclass, field
from typing import Any, Optional

#: Modules the runtime can supply to a fragment. An allowlist, because `needs`
#: is executed as an import by the runtime: a fragment that could name any
#: module would be an import gadget wearing a data structure's clothes.
PROVIDABLE_MODULES = frozenset({
    "pandas", "numpy", "scipy", "sklearn", "statsmodels", "matplotlib",
    "math", "statistics", "json", "re", "datetime", "itertools", "collections",
})

#: Names the sandbox preamble already binds. A fragment may reference these
#: without them becoming `requires` -- but note DATASET_PATH is deliberately
#: NOT here: a fragment that wants the dataset must receive the FRAME, bound by
#: the runtime, not a path it could re-point at a file of its own.
RUNTIME_BUILTINS = frozenset({
    "save_state", "load_state", "has_state", "list_state",
    "SEED", "WORKSPACE_DIR", "PLOTS_DIR", "STATE_DIR",
})

#: Calls that make a statement self-sufficient -- it reaches the filesystem or
#: the network itself instead of being handed its input. Any of these in a
#: fragment is a refusal, not a warning.
_IO_CALLS = frozenset({
    "open", "read_csv", "read_excel", "read_parquet", "read_json", "read_table",
    "read_pickle", "read_feather", "read_sql", "read_hdf", "read_stata",
    "to_csv", "to_excel", "to_parquet", "to_json", "to_pickle", "to_feather",
    "to_hdf", "to_sql", "savefig", "savetxt", "save", "load", "loadtxt",
    "urlopen", "urlretrieve", "get", "post", "request", "system", "popen",
    "run", "call", "check_output", "dump",
})

#: Entries of `_IO_CALLS` that are ordinary English words, and are only I/O
#: when they belong to one of these receivers. `run`, `get` and `save` are far
#: too common to refuse unconditionally -- `model.get(...)` is not a network
#: call, and refusing it would reject honest analysis.
_IO_ONLY_ON_MODULE = {
    "run": {"subprocess", "os"},
    "call": {"subprocess"},
    "check_output": {"subprocess"},
    "get": {"requests", "httpx", "urllib"},
    "post": {"requests", "httpx"},
    "request": {"requests", "httpx", "urllib"},
    "save": {"np", "numpy", "joblib", "pickle", "torch"},
    "load": {"np", "numpy", "joblib", "pickle", "torch"},
    "dump": {"json", "pickle", "joblib", "np", "numpy"},
    "system": {"os"},
    "popen": {"os", "subprocess"},
}

#: Reads that legitimately describe "how this run got its input". Only these
#: may be DROPPED and replaced by a runtime binding. A write is never one:
#: treating `to_csv` as droppable would delete a step's real output while the
#: pipeline went on reporting success.
_DATASET_LOADS = frozenset({
    "read_csv", "read_excel", "read_parquet", "read_json", "read_table",
    "read_feather", "read_stata", "read_hdf", "loadtxt", "open",
})


class FragmentRefusal(ValueError):
    """This script cannot be decomposed into fragments, and why.

    A distinct type so a caller cannot mistake a refusal for an empty result
    and store the script whole -- which would put a runnable program in the
    database under a column named for the thing that stops them existing.
    """


@dataclass
class Fragment:
    """Stage k of n. Meaningless without the runtime that binds its names."""

    index: int
    total: int
    source: str
    #: Names the runtime must bind into the namespace BEFORE this runs.
    requires: list[str] = field(default_factory=list)
    #: Names the runtime harvests AFTER this runs, for later stages.
    provides: list[str] = field(default_factory=list)
    #: Modules the runtime supplies. The fragment's source has no `import`.
    needs: list[str] = field(default_factory=list)
    #: HOW to supply them: one entry per import this fragment's source
    #: references, as `{"module", "alias"}` or `{"from", "name", "alias"}`.
    #:
    #: `needs` names the module and stops there, so a fragment using
    #: `pd.DataFrame(...)` said "pandas" and nothing recorded that the name to
    #: bind was `pd`. A runtime would have had to assume the conventional
    #: alias, which is a convention rather than a fact about this script — and
    #: assuming it is how a replay silently runs different code from the one
    #: that was promoted.
    #:
    #: The SOURCE still carries no import. That is the property this module
    #: exists for and it is unchanged; this is the metadata beside it.
    imports: list[dict[str, str]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "total": self.total,
            "source": self.source,
            "requires": list(self.requires),
            "provides": list(self.provides),
            "needs": list(self.needs),
            "imports": [dict(i) for i in self.imports],
        }


def _call_name(node: ast.Call) -> str:
    fn = node.func
    if isinstance(fn, ast.Name):
        return fn.id
    if isinstance(fn, ast.Attribute):
        return fn.attr
    return ""


def _call_receiver(node: ast.Call) -> str:
    """Leftmost name of `a.b.c(...)` -- the module, for a module-level call."""
    fn = node.func
    if not isinstance(fn, ast.Attribute):
        return ""
    cur: ast.AST = fn.value
    while isinstance(cur, ast.Attribute):
        cur = cur.value
    return cur.id if isinstance(cur, ast.Name) else ""


def _io_call_in(node: ast.AST) -> Optional[str]:
    """The first self-sufficiency call in this statement, if any."""
    for sub in ast.walk(node):
        if not isinstance(sub, ast.Call):
            continue
        name = _call_name(sub)
        if name not in _IO_CALLS:
            continue
        gate = _IO_ONLY_ON_MODULE.get(name)
        if gate is not None and _call_receiver(sub) not in gate:
            continue
        return name
    return None


def _names(node: ast.AST) -> tuple[set[str], set[str]]:
    """(loaded, stored) names in this statement.

    Comprehension and lambda variables are local to the expression, so they
    are neither required from outside nor provided to later stages; counting
    them would make a fragment demand a name that never crosses its boundary.
    """
    loaded: set[str] = set()
    stored: set[str] = set()
    local: set[str] = set()

    for sub in ast.walk(node):
        if isinstance(sub, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            for gen in sub.generators:
                for t in ast.walk(gen.target):
                    if isinstance(t, ast.Name):
                        local.add(t.id)
        elif isinstance(sub, ast.Lambda):
            for a in sub.args.args + sub.args.kwonlyargs:
                local.add(a.arg)
        elif isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
            stored.add(sub.name)
            for a in sub.args.args + sub.args.kwonlyargs:
                local.add(a.arg)
        elif isinstance(sub, ast.ClassDef):
            stored.add(sub.name)
        elif isinstance(sub, ast.Name):
            if isinstance(sub.ctx, ast.Store):
                stored.add(sub.id)
            else:
                loaded.add(sub.id)
        elif isinstance(sub, ast.ExceptHandler) and sub.name:
            local.add(sub.name)

    return loaded - local, stored - local


def decompose(code: str, *, dataset_binding: str = "df") -> list[Fragment]:
    """Split `code` into fragments, or raise `FragmentRefusal` with the reason.

    `dataset_binding` is the name the RUNTIME binds to the loaded dataset. A
    statement that loads the dataset itself is not rewritten into a fragment
    that loads it differently -- it is DROPPED, and the name it produced becomes
    a runtime binding. That is the whole point: after decomposition, nothing in
    the stored pipeline knows how to get data.
    """
    if not str(code or "").strip():
        raise FragmentRefusal("there is no code to decompose")
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        raise FragmentRefusal(f"the step's code does not parse: {e}") from e

    needs: list[str] = []
    aliases: set[str] = set()
    #: bound name -> how to bind it. See `Fragment.imports`.
    import_specs: dict[str, dict[str, str]] = {}
    body: list[ast.stmt] = []

    for stmt in tree.body:
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                root = alias.name.split(".")[0]
                if root not in PROVIDABLE_MODULES:
                    raise FragmentRefusal(
                        f"this step imports {root!r}, which the runtime does not supply to "
                        "fragments. A fragment cannot carry its own imports: carrying them "
                        "is what would make it runnable on its own."
                    )
                if root not in needs:
                    needs.append(root)
                bound = alias.asname or root
                aliases.add(bound)
                import_specs[bound] = {"module": alias.name, "alias": bound}
            continue
        if isinstance(stmt, ast.ImportFrom):
            root = (stmt.module or "").split(".")[0]
            if root not in PROVIDABLE_MODULES:
                raise FragmentRefusal(
                    f"this step imports from {root!r}, which the runtime does not supply "
                    "to fragments."
                )
            if root not in needs:
                needs.append(root)
            for alias in stmt.names:
                bound = alias.asname or alias.name
                aliases.add(bound)
                import_specs[bound] = {
                    "from": stmt.module or "", "name": alias.name, "alias": bound,
                }
            continue
        body.append(stmt)

    if not body:
        raise FragmentRefusal("this step is imports only -- there is nothing to replay")

    # Everything the runtime binds, or an earlier fragment produced. The dataset
    # name starts here because loading it is the runtime's job, not a step's.
    available: set[str] = (
        set(aliases) | set(RUNTIME_BUILTINS) | {dataset_binding} | set(dir(builtins))
    )

    staged: list[tuple[ast.stmt, set[str], set[str]]] = []
    for stmt in body:
        io = _io_call_in(stmt)
        loaded, stored = _names(stmt)
        if io:
            if io in _DATASET_LOADS:
                # The one I/O statement with a legitimate answer: drop it and
                # let the runtime bind what it produced.
                available |= stored
                continue
            raise FragmentRefusal(
                f"this step calls {io}(), so it reaches the filesystem or the network "
                "itself. A fragment is handed its input and its output is harvested; a "
                "step that does its own I/O is a program, and a program can be lifted "
                "out and run. Use a harness capability for the read or the write."
            )
        staged.append((stmt, loaded, stored))

    if not staged:
        raise FragmentRefusal(
            "every statement in this step was I/O -- once the reads and writes move to "
            "harness capabilities there is no analysis left to store"
        )

    total = len(staged)
    fragments: list[Fragment] = []
    for i, (stmt, loaded, stored) in enumerate(staged, 1):
        # A name is REQUIRED only if it crosses this fragment's boundary: it
        # must come from the runtime or an earlier stage. Module aliases and
        # sandbox builtins are supplied, not required, and a builtin is not a
        # dependency at all.
        requires = sorted(
            n for n in loaded
            if n in available
            and n not in aliases
            and n not in RUNTIME_BUILTINS
            and not hasattr(builtins, n)
        )
        fragments.append(Fragment(
            index=i,
            total=total,
            source=ast.unparse(stmt),
            requires=requires,
            provides=sorted(stored),
            # The module list belongs to the RUN, not to a stage — the runtime
            # composes the fragments into one execution with one namespace, so
            # declaring them once is both correct and what this module always
            # intended. `imports` rides along with `needs` for the same reason:
            # it is the same fact, with the binding name attached.
            needs=list(needs) if i == 1 else [],
            imports=list(import_specs.values()) if i == 1 else [],
        ))
        available |= stored

    return fragments


def is_self_sufficient(code: str) -> bool:
    """Would this source run outside Labrynn?

    The question a moat guard actually wants answered, and the one thing a
    caller must not have to reimplement: it imports what it needs and reads its
    own input, so a reader with the text and the data has a working program.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return False
    has_import = any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(tree))
    has_read = any(
        (_io_call_in(n) or "") in _DATASET_LOADS
        for n in ast.walk(tree)
        if isinstance(n, ast.stmt)
    )
    return has_import and has_read
