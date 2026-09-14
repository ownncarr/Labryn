"""What a run's final analysis WAS, as variables and as runnable code.

A run ends with prose and an evidence ledger. Neither is something an analyst
can re-run, nor something a reviewer can check line by line: "religiosity rises
with days since the last period" does not say which column was the outcome,
which were held fixed, or how `days_since_last_period` came to exist at all.

This reads the steps back and states the analysis the run actually performed --
the role each column played, the pandas that produced the analysed frame, and
the model that was fitted.

NOTHING HERE DECIDES ANYTHING. Every field is read off a step the run took. The
roles come from the arguments of the `test_hypothesis` call the run finished on;
the transform is the run's own `run_python` source with its file I/O removed;
the model mirrors the fit `test_hypothesis` itself selects. Anything that could
not be read off a step is named in `gaps` and left empty, because a spec that
quietly invents the missing half is worse than one that is short: the reader
cannot tell which parts were measured.

WHY THE I/O IS STRIPPED. A run derives columns by reading a csv, adding to it
and writing a new csv, so its code is a script, not a function. The derivation
-- the part worth handing to anyone -- is the statements BETWEEN the read and
the write, and those are already frame-in/frame-out. Removing the two ends is a
rewrite of the plumbing, not of the analysis.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

#: Roles a column can play in an analysis, in the order a reader expects them.
#: `test_hypothesis`'s own arguments are the source: `feature` is what varies,
#: `target` is what is measured, `controls` are held fixed, and `stratify_by`
#: splits the estimate -- which is a moderator by another name.
IV, DV, CONTROL, MODERATOR = "iv", "dv", "control", "moderator"


@dataclass(frozen=True)
class Variable:
    role: str
    column: str
    description: str

    def __str__(self) -> str:
        return f"{self.role.upper()}: {self.column} -- {self.description}"


@dataclass(frozen=True)
class AnalysisSpec:
    """The run's final analysis, stated so it can be re-run or reviewed."""

    frame_path: str
    variables: tuple[Variable, ...]
    transform_code: str
    model_code: str
    gaps: tuple[str, ...] = field(default_factory=tuple)

    def columns(self, role: str) -> tuple[str, ...]:
        return tuple(v.column for v in self.variables if v.role == role)

    def __str__(self) -> str:
        lines = [f"analysis over {self.frame_path}"]
        lines += [f"  {v}" for v in self.variables]
        if self.gaps:
            lines.append("  NOT RECOVERED:")
            lines += [f"    - {g}" for g in self.gaps]
        return "\n".join(lines)


#: How a step that has been through persistence carries the real one.
#:
#: `api/workflows._as_investigation_step` reshapes a `Step` so it survives
#: `InvestigationStep` validation -- `title`, `stdout`, `codeSnippet` -- and
#: keeps the loop's own decision under this key. A reader that did not know
#: that would find no `tool` on any step and conclude the run tested nothing,
#: WITHOUT SAYING SO, which is the one failure mode this module must not have.
_WRAPPED = "agentAction"


def _get(step: Any, name: str, default: Any = None) -> Any:
    """One step, whatever shape it arrives in.

    Three exist: the loop's `Step` dataclass in process, a plain dict in a run
    log, and a persisted investigation record wrapping the dict.
    """
    if isinstance(step, dict):
        if name not in step and isinstance(step.get(_WRAPPED), dict):
            return step[_WRAPPED].get(name, default)
        return step.get(name, default)
    return getattr(step, name, default)


#: What `Step.to_dict` appends to an argument it shortened. A snippet that went
#: through persistence can arrive cut mid-statement, and the cut is the reason
#: it will not parse -- so the gap says that rather than blaming the syntax.
_TRUNCATED = "…"


# --------------------------------------------------------------------------
# the transform
# --------------------------------------------------------------------------

def _read_csv_path(node: ast.AST) -> Optional[str]:
    """The literal path of a `pd.read_csv('...')` call, or None."""
    if not isinstance(node, ast.Call):
        return None
    func = node.func
    if not (isinstance(func, ast.Attribute) and func.attr == "read_csv"):
        return None
    if not node.args or not isinstance(node.args[0], ast.Constant):
        return None
    value = node.args[0].value
    return value if isinstance(value, str) else None


def _to_csv_target(node: ast.AST) -> Optional[tuple[str, str]]:
    """`frame.to_csv('path')` as (frame name, path), or None."""
    if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
        return None
    call = node.value
    func = call.func
    if not (isinstance(func, ast.Attribute) and func.attr == "to_csv"):
        return None
    if not isinstance(func.value, ast.Name):
        return None
    if not call.args or not isinstance(call.args[0], ast.Constant):
        return None
    path = call.args[0].value
    return (func.value.id, path) if isinstance(path, str) else None


def _same_file(a: str, b: str) -> bool:
    """Paths written by a run and read back by it, compared by basename.

    A run writes `data/x.csv` and may read it back as `./data/x.csv` or as an
    absolute path the workspace resolved. Comparing the whole string breaks the
    chain on a difference that means nothing.
    """
    return a.replace("\\", "/").rsplit("/", 1)[-1] == b.replace("\\", "/").rsplit("/", 1)[-1]


def transform_from_code(
    snippets: Iterable[Any], dataset_path: str, *, param: str = "df"
) -> tuple[str, tuple[str, ...]]:
    """The run's derivations, rewritten as one `transform(df)`.

    A run derives columns two ways and BOTH have to arrive here. `run_python`
    is free-form source, handled below by rewriting its file I/O away.
    `transform_data` is an op log, and `data_engine.pandas_for` mirrors it back
    into pandas -- a list among the snippets is one of those logs.

    MEASURED, BLADE `reading`. The run filtered to `dyslexia == 1` with
    `transform_data` and derived nothing in python, so a version of this that
    read only `run_python` emitted `def transform(df): pass` -- the identity --
    for a run that had genuinely performed a transform. The submission then
    scored zero on transforms because of THIS function, not because of anything
    the engine did, which is the one kind of result that must never be reported
    as a measurement of the engine.

    Returns the source and the gaps -- steps that could not be carried over. A
    snippet that does not parse is skipped whole and reported; half a derivation
    is not a derivation.
    """
    from app.engines.data_engine import pandas_for

    body: list[str] = []
    gaps: list[str] = []
    #: What each frame NAME currently holds, as a path, so a later
    #: `pd.read_csv` of a file this run wrote becomes an alias rather than a
    #: read of a file the reader does not have.
    written: dict[str, str] = {}
    current = param

    for snippet in snippets:
        # An op LOG, not source. Mirrored back to pandas by its owning module.
        if isinstance(snippet, (list, tuple)):
            emitted, missed = pandas_for(snippet)
            body.extend(emitted)
            gaps.extend(missed)
            if emitted and current != param:
                # The ops act on `df` by name, so the running frame is `df`
                # again from here.
                body.insert(len(body) - len(emitted), f"df = {current}")
                current = param
            continue
        text = str(snippet or "").strip()
        if not text:
            continue
        try:
            tree = ast.parse(text)
        except SyntaxError as exc:
            gaps.append(
                "a run_python step was SHORTENED in storage and is cut mid-statement, "
                "so its derivation is not in the transform"
                if text.endswith(_TRUNCATED) else
                f"a run_python step did not parse ({exc.msg}); its code is not in the transform"
            )
            continue

        for stmt in tree.body:
            # --- a read: either the source file, or one this run wrote -------
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                path = _read_csv_path(stmt.value)
                if path is not None:
                    name = stmt.targets[0].id
                    if _same_file(path, dataset_path) or any(_same_file(path, p) for p in written.values()):
                        if name != current:
                            body.append(f"{name} = {current}")
                            current = name
                        continue
                    gaps.append(
                        f"the transform reads {path!r}, which is neither the dataset nor "
                        f"a file this run produced; the read is kept as written"
                    )

            # --- a write: drop it, but remember what the name held -----------
            target = _to_csv_target(stmt)
            if target is not None:
                name, path = target
                written[name] = path
                current = name
                continue

            body.append(ast.unparse(stmt))

    if not body:
        gaps.append("the run derived nothing in python, so the transform is the identity")
        body = [f"pass"]

    indented = "\n".join("    " + line for chunk in body for line in chunk.splitlines())
    source = f"def transform({param}):\n{indented}\n    return {current}\n"
    return source, tuple(gaps)


# --------------------------------------------------------------------------
# the model
# --------------------------------------------------------------------------

#: `test_hypothesis` picks logit for a binary target and OLS otherwise. Mirrored
#: here rather than re-decided, so the emitted model is the one that was run.
_BINARY = re.compile(r"\blogi(?:t|stic)\b", re.I)


def model_from_test(observation: str, variables: Iterable[Variable]) -> str:
    """A statsmodels fit of the columns the test used, in the family it used."""
    vs = list(variables)
    dv = next((v.column for v in vs if v.role == DV), "")
    terms: list[str] = []
    for v in vs:
        if v.role == IV:
            terms.append(v.column)
        elif v.role == MODERATOR:
            terms.append(f"{v.column} * {vs[0].column}" if vs else v.column)
        elif v.role == CONTROL:
            terms.append(v.column)
    rhs = " + ".join(terms) if terms else "1"
    fit = "logit" if _BINARY.search(str(observation or "")) else "ols"
    return (
        "def model(df):\n"
        "    import statsmodels.formula.api as smf\n"
        f"    return smf.{fit}({('%s ~ %s' % (dv, rhs))!r}, data=df).fit()\n"
    )


# --------------------------------------------------------------------------
# the whole spec
# --------------------------------------------------------------------------

def _descriptions(steps: Iterable[Any]) -> dict[str, str]:
    """What the run SAID about a column, keyed by the column it named.

    `record_hypothesis` states a claim in words before it is tested, and that
    sentence is the only description of a variable a run ever produces. Using
    it keeps the spec's prose the run's own.
    """
    out: dict[str, str] = {}
    for step in steps:
        if _get(step, "tool") != "record_hypothesis":
            continue
        args = _get(step, "args") or {}
        column = str(args.get("feature") or "").strip()
        claim = str(args.get("hypothesis") or "").strip()
        if column and claim:
            out.setdefault(column, claim)
    return out


def from_steps(steps: Iterable[Any], dataset_path: str) -> Optional[AnalysisSpec]:
    """The analysis a run finished on, or None if it never tested one.

    The LAST successful `test_hypothesis` is the analysis: a run that tested
    three things and then tested a fourth was narrowing, and the fourth is what
    it settled on. Returning None rather than the first is the difference
    between reporting a conclusion and reporting a detour.
    """
    steps = list(steps)
    tests = [
        s for s in steps
        if _get(s, "tool") == "test_hypothesis" and _get(s, "ok", True)
        and (_get(s, "args") or {}).get("feature")
        and (_get(s, "args") or {}).get("target")
    ]
    if not tests:
        return None

    test = tests[-1]
    args = _get(test, "args") or {}
    said = _descriptions(steps)

    def described(column: str) -> str:
        return said.get(column, column)

    feature = str(args.get("feature"))
    target = str(args.get("target"))
    variables = [
        Variable(IV, feature, described(feature)),
        Variable(DV, target, described(target)),
    ]
    for control in args.get("controls") or []:
        column = str(control).strip()
        if column:
            variables.append(Variable(CONTROL, column, described(column)))
    moderator = str(args.get("stratify_by") or "").strip()
    if moderator:
        variables.append(Variable(MODERATOR, moderator, described(moderator)))

    # BOTH derivation routes, in the order the run took them -- a filter that
    # ran before a python step and one that ran after produce different frames.
    snippets: list[Any] = []
    for step in steps[: steps.index(test)]:
        if not _get(step, "ok", True):
            continue
        # NOT `args` -- that name holds the TEST's arguments, which `frame_path`
        # below still needs. Rebinding it here made every spec report the
        # dataset as its analysed frame instead of the file the test ran on.
        step_args = _get(step, "args") or {}
        if _get(step, "tool") == "run_python":
            snippets.append(str(step_args.get("code") or ""))
        elif _get(step, "tool") == "transform_data":
            snippets.append(list(step_args.get("ops") or []))
    transform_code, gaps = transform_from_code(snippets, dataset_path)

    return AnalysisSpec(
        frame_path=str(args.get("path") or dataset_path),
        variables=tuple(variables),
        transform_code=transform_code,
        model_code=model_from_test(_get(test, "observation") or "", variables),
        gaps=gaps,
    )
