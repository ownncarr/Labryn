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


def _args(step: Any) -> dict:
    """A step's arguments, ALWAYS as a dict.

    `or {}` catches a falsy value and nothing else. The same log round trip
    that turned an `ops` list into the STRING "[{'op': 'filter'...}]" turns any
    other argument object into a string too, and `"...".get(...)` raises
    AttributeError -- out of `from_steps`, out of
    `generate_reproducibility_script`, taking the finished run's script and, in
    a batch, the task with it. `api/workflows` already defends this way; four
    call sites here did not.

    A spec builder runs AFTER the work is done and is the last place in the
    system that may fail a run.
    """
    args = _get(step, "args")
    return args if isinstance(args, dict) else {}


#: What `Step.to_dict` appends to an argument it shortened. A snippet that went
#: through persistence can arrive cut mid-statement, and the cut is the reason
#: it will not parse -- so the gap says that rather than blaming the syntax.
_TRUNCATED = "…"


def _hole(reasons: Iterable[str]) -> str:
    """The statement that stops an INCOMPLETE transform from returning a frame.

    A step that could not be carried over leaves a hole the code runs straight
    through: `[filter, aggregate, sort]` emits filter and sort back to back, the
    function executes, and it returns a frame that is NOT the frame the run
    analysed -- with the missing rollup present only as a comment. The gap was
    stated honestly and the runnable transform/model pair beside it still
    produced a number, which is the version of this failure that gets believed.

    So an incomplete transform REFUSES rather than returns. The recovered code
    stays below it, readable and reviewable; it just cannot be mistaken for the
    whole derivation.
    """
    listed = "; ".join(reasons)
    return (
        "raise NotImplementedError("
        + repr("this transform is INCOMPLETE -- it does not rebuild the frame the "
               "run analysed, so its output is not that frame: " + listed)
        + ")"
    )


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
    #: Gaps that are HOLES -- a step missing from `body` rather than a note
    #: about a step that IS in it. A foreign-file read is kept as written and
    #: is not one; an op with no emitter is.
    holes: list[str] = []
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
            holes.extend(missed)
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
            reason = (
                "a run_python step was SHORTENED in storage and is cut mid-statement, "
                "so its derivation is not in the transform"
                if text.endswith(_TRUNCATED) else
                f"a run_python step did not parse ({exc.msg}); its code is not in the transform"
            )
            gaps.append(reason)
            holes.append(reason)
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
    else:
        # The run's own code assigned into the frame it was handed; a REUSABLE
        # transform must not, or calling it twice raises on an already-derived
        # column and the caller's frame is silently altered either way.
        body.insert(0, f"{param} = {param}.copy()")
    if holes:
        body.insert(0, _hole(holes))

    indented = "\n".join("    " + line for chunk in body for line in chunk.splitlines())
    source = f"def transform({param}):\n{indented}\n    return {current}\n"
    return source, tuple(gaps)


# --------------------------------------------------------------------------
# the model
# --------------------------------------------------------------------------

#: THE FAMILY AS A FIELD, not as a word somewhere in the prose.
#:
#: `multivariate.FitResult` decides logistic-vs-OLS and carries it as `model`;
#: `_finish_test` prints that field into the observation's header as
#: `model=<family>`. A regex for `\blogi(?:t|stic)\b` ANYWHERE in the
#: observation read "the target is continuous, so a logistic model would be
#: wrong; fitted OLS" as a logit -- any negation, aside or comparison in the
#: run's own narration flipped the declared family, and the spec then stated a
#: model the run never fitted.
_MODEL_FIELD = re.compile(r"\bmodel=([A-Za-z_]+)")
#: A categorical feature is fitted as an ANOVA over its LEVELS, which in a
#: formula is `C(x)`. Written plainly it is a different model.
_ANOVA = re.compile(r"^TEST:\s*anova\b", re.M)
#: `multivariate.stratified_association` skips a level with fewer rows.
_MIN_STRATUM_ROWS = 20


def model_from_test(observation: str, variables: Iterable[Variable]) -> str:
    """A statsmodels fit of the columns the test used, in the family it used."""
    text = str(observation or "")
    vs = list(variables)
    dv = next((v.column for v in vs if v.role == DV), "")
    categorical = bool(_ANOVA.search(text))
    terms: list[str] = []
    for v in vs:
        if v.role == IV:
            terms.append(f"C({v.column})" if categorical else v.column)
        elif v.role == CONTROL:
            terms.append(v.column)
        # MODERATOR is deliberately NOT a term here. See below.
    rhs = " + ".join(terms) if terms else "1"
    declared = _MODEL_FIELD.search(text)
    family = (declared.group(1) if declared else "").lower()
    # Only the adjusted and timeseries branches print a family, and only they
    # can choose logit; a bivariate test prints none and is a linear fit.
    fit = "logit" if family.startswith("logi") else "ols"
    formula = f"{dv} ~ {rhs}"

    # STRATIFIED IS NOT AN INTERACTION. `stratify_by` re-estimates the effect
    # SEPARATELY INSIDE EVERY LEVEL -- `multivariate.stratified_association`
    # groups on the column as a string and fits one adjusted model per group,
    # skipping levels under 20 rows. `g * f` is ONE POOLED MODEL with an extra
    # term: different design matrix, different degrees of freedom, different
    # estimand. Emitting it stated one analysis while the run had performed
    # another, which is the same defect as an unemitted op -- code that runs,
    # looks right, and answers a different question.
    moderator = next((v.column for v in vs if v.role == MODERATOR), "")
    if moderator:
        return (
            "def model(df):\n"
            "    import statsmodels.formula.api as smf\n"
            f"    # the run STRATIFIED by {moderator!r}: one fit per level, not one pooled model\n"
            f"    return {{str(level): smf.{fit}({formula!r}, data=part).fit()\n"
            f"            for level, part in df.groupby(df[{moderator!r}].astype(str), sort=True)\n"
            f"            if len(part) >= {_MIN_STRATUM_ROWS}}}\n"
        )
    return (
        "def model(df):\n"
        "    import statsmodels.formula.api as smf\n"
        f"    return smf.{fit}({formula!r}, data=df).fit()\n"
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
        args = _args(step)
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
    steps = list(steps or [])
    tests = [
        s for s in steps
        if _get(s, "tool") == "test_hypothesis" and _get(s, "ok", True)
        and _args(s).get("feature") and _args(s).get("target")
    ]
    if not tests:
        return None

    test = tests[-1]
    args = _args(test)
    said = _descriptions(steps)
    gaps: list[str] = []

    feature = str(args.get("feature"))
    target = str(args.get("target"))
    variables = [
        # THE CLAIM IS ABOUT THE FEATURE IT WAS RECORDED FOR. `_descriptions`
        # keys on `record_hypothesis.feature`, so a column that was a DRIVER in
        # an early hypothesis and a CONTROL in the final test inherited a
        # sentence asserting it drives the outcome -- a claim about a variable
        # in a role it no longer holds. Only the IV carries its own claim; every
        # other role falls back to the column NAME, which invents nothing.
        Variable(IV, feature, said.get(feature, feature)),
        Variable(DV, target, target),
    ]
    # A BARE STRING IS ONE COLUMN NAME, not one per character. `_cols` reads it
    # that way everywhere else in the engine; iterating it here wrote
    # `smf.ols('t ~ f + a + g + e')` for `controls: "age"` -- a spec ASSERTING
    # three held-fixed columns the run never had. A control that is not a name
    # at all is named in `gaps` rather than str()'d into the formula, which is
    # how `[{"column": "age"}, 42, None]` became controls literally called
    # "{'column': 'age'}", "42" and "None".
    controls = args.get("controls")
    if isinstance(controls, str):
        controls = [controls]
    elif not isinstance(controls, (list, tuple)):
        if controls:
            gaps.append(
                f"the test's `controls` arrived as {type(controls).__name__}, not a list "
                "of column names, so no held-fixed columns are in the model"
            )
        controls = []
    for control in controls:
        if not isinstance(control, str) or not control.strip():
            gaps.append(
                f"a control arrived as {control!r}, which is not a column name; "
                "it is not in the model"
            )
            continue
        variables.append(Variable(CONTROL, control.strip(), control.strip()))
    moderator = str(args.get("stratify_by") or "").strip()
    if moderator:
        variables.append(Variable(MODERATOR, moderator, moderator))

    # BOTH derivation routes, in the order the run took them -- a filter that
    # ran before a python step and one that ran after produce different frames.
    snippets: list[Any] = []
    for step in steps[: steps.index(test)]:
        if not _get(step, "ok", True):
            continue
        # NOT `args` -- that name holds the TEST's arguments, which `frame_path`
        # below still needs. Rebinding it here made every spec report the
        # dataset as its analysed frame instead of the file the test ran on.
        step_args = _args(step)
        if _get(step, "tool") == "run_python":
            snippets.append(str(step_args.get("code") or ""))
        elif _get(step, "tool") == "transform_data":
            # ONLY A REAL OP LIST. `list()` of a string yields one entry per
            # CHARACTER, which is how a logged `ops` value reached `pandas_for`
            # as `'['`. It no longer crashes -- but it turns one unreadable
            # argument into forty identical gap lines, burying every real one.
            ops = step_args.get("ops")
            snippets.append(list(ops) if isinstance(ops, (list, tuple)) else [ops])
    transform_code, transform_gaps = transform_from_code(snippets, dataset_path)

    return AnalysisSpec(
        frame_path=str(args.get("path") or dataset_path),
        variables=tuple(variables),
        transform_code=transform_code,
        model_code=model_from_test(_get(test, "observation") or "", variables),
        gaps=tuple(gaps) + tuple(transform_gaps),
    )
