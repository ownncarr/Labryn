"""Running fragments that cannot run on their own.

`pipeline_fragments` decomposes a stored script into stages of which NONE is
self-sufficient: no imports, no I/O, no context, and every name it needs bound
from outside. That is the non-exportability constraint made structural rather
than enforced by the doors around the database.

It had no runtime, and that is why nothing called it. A decomposition nobody
can replay is a decomposition nobody can afford to store, so pipelines went on
keeping the whole script in a `code` column — a self-sufficient program, one
SELECT away from running anywhere.

WHAT IS STORED AND WHAT IS BUILT
--------------------------------
The database holds FRAGMENTS. This module composes them, at execution time,
into a program and hands it to the sandbox. The composed text is never written
down, never returned to a caller, and exists for as long as one subprocess
takes to run.

That is the whole mechanism, and it is worth being precise about what it buys:
an attacker with the database has stages with no imports, no reads, and free
variables bound to nothing. Rebuilding a working program from those is not
reading a file; it is redoing the analysis with the answers in front of you.
`pipeline_fragments` states the same ceiling honestly — this makes an extracted
pipeline USELESS, not unreadable.

WHY ONE EXECUTION AND NOT ONE PER STAGE
---------------------------------------
`Fragment.needs` belongs to the RUN, not to a stage — `pipeline_fragments`
declares the module list once, on the first fragment, and its tests say so in
as many words. That describes a runtime with ONE namespace, which is this one:
the fragments are concatenated in order and run together, so a name provided by
stage 2 is simply in scope for stage 5.

Running each stage in its own sandbox execution would need every intermediate
pickled to disk between stages (each execution is a fresh interpreter, which is
why `save_state`/`load_state` exist at all) and would buy only per-stage error
attribution. That attribution is available without paying for it: a traceback
QUOTES the line that raised, and `_stage_from_traceback` matches that text back
to the stage that owns it. Line numbers cannot be used for this — the sandbox
prepends its own preamble, so the executed file's line 39 is not line 39 of
what was composed, and a line-number map put the failure one stage late.

WHAT IT REFUSES
---------------
The composition is the last place a fragment's declared needs are checked
before they become real imports, so it checks them rather than trusting the
row: a `needs` entry outside `PROVIDABLE_MODULES` is an import gadget wearing a
data structure's clothes, and a fragment whose source has acquired an `import`
since it was stored is no longer a fragment.
"""
from __future__ import annotations

import ast
import logging
from dataclasses import dataclass
from typing import Any, Optional, Sequence

from app.engines.pipeline_fragments import PROVIDABLE_MODULES, Fragment

logger = logging.getLogger(__name__)


class FragmentRuntimeError(RuntimeError):
    """A set of fragments could not be composed, and why."""


@dataclass
class Composition:
    """A runnable program built from fragments.

    Carries the source and nothing else. It briefly also carried a line-number
    map so a traceback could be attributed to a stage — removed when attribution
    moved to matching the line a traceback QUOTES, because the sandbox prepends
    its own preamble and line numbers do not survive that offset (measured: the
    attribution came out one stage late). Keeping the map would have left an API
    with one caller and a wrong answer.
    """

    source: str


def _import_line(spec: dict[str, str]) -> str:
    """One import statement from a recorded binding.

    Built from the RECORDED module and alias rather than from a convention:
    `needs` says "pandas" and only `imports` says the source calls it `pd`.
    """
    alias = str(spec.get("alias") or "").strip()
    module = str(spec.get("module") or "").strip()
    origin = str(spec.get("from") or "").strip()
    name = str(spec.get("name") or "").strip()
    if origin and name:
        line = f"from {origin} import {name}"
        return f"{line} as {alias}" if alias and alias != name else line
    if module:
        root = module.split(".")[0]
        return (f"import {module} as {alias}"
                if alias and alias != root else f"import {module}")
    raise FragmentRuntimeError(f"an import binding names no module: {spec!r}")


def _checked_module(spec: dict[str, str]) -> str:
    """The root module of a binding, refused if the runtime may not supply it.

    Checked HERE as well as at decomposition, because this is the point where a
    declared need becomes a real import. A row edited between the two — or
    written by an older version — must not be able to name `os` and be obeyed.
    """
    root = str(spec.get("module") or spec.get("from") or "").split(".")[0]
    if root not in PROVIDABLE_MODULES:
        raise FragmentRuntimeError(
            f"a fragment asks for {root!r}, which the runtime does not supply. "
            "The providable set is a security boundary, not a convenience list: "
            "`needs` is executed as an import."
        )
    return root


def compose(
    fragments: Sequence[Fragment],
    *,
    dataset_binding: str = "df",
    dataset_path: Optional[str] = None,
) -> Composition:
    """Build the program these fragments describe.

    Never stored, never returned to a caller who is not about to execute it.
    """
    if not fragments:
        raise FragmentRuntimeError("there are no fragments to run")

    ordered = sorted(fragments, key=lambda f: f.index)
    lines: list[str] = []

    # Imports first, from the run's own recorded bindings.
    seen: set[str] = set()
    for fragment in ordered:
        for spec in fragment.imports or []:
            _checked_module(spec)
            line = _import_line(spec)
            if line not in seen:
                seen.add(line)
                lines.append(line)

    # The dataset is the RUNTIME's to load. A fragment that wanted to read it
    # would have been refused at decomposition — that is the point of dropping
    # the read and binding the frame instead.
    if dataset_path:
        lines += [
            "import pandas as _labrynn_pd",
            f"{dataset_binding} = _labrynn_pd.read_csv(DATASET_PATH)",
        ]

    for fragment in ordered:
        if _has_import(fragment.source):
            raise FragmentRuntimeError(
                f"stage {fragment.index} carries an `import`, so it is not a fragment. "
                "A fragment's source contains no imports by construction; one that "
                "does was not produced by this decomposition."
            )
        lines.append(fragment.source)

    return Composition(source="\n".join(lines) + "\n")


@dataclass
class FragmentRun:
    ok: bool
    stdout: str = ""
    error: str = ""
    #: Which stage the traceback points at, where one can be attributed.
    failed_stage: Optional[int] = None
    stages: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok, "stdout": self.stdout, "error": self.error,
            "failedStage": self.failed_stage, "stages": self.stages,
        }


def ordered_sources(fragments: Sequence[Fragment]) -> list[tuple[int, str]]:
    """`(index, source)` in stage order."""
    return [(f.index, f.source) for f in sorted(fragments, key=lambda f: f.index)]


def _stage_from_traceback(
    error: str, sources: Sequence[tuple[int, str]]
) -> Optional[int]:
    """Which stage raised, read from the LINE THE TRACEBACK QUOTES.

    A traceback carries the offending source text, and that text survives the
    preamble offset that defeats line numbers. Where the same line appears in
    two stages the answer is genuinely ambiguous and None is returned — a
    confident wrong stage number is worse than no stage number, because it
    sends a reader to rewrite the wrong piece of the analysis.
    """
    if not error:
        return None
    # The frames, innermost last — the same order a traceback prints them.
    quoted = [
        line.strip() for line in error.splitlines()
        if line.startswith("    ") and line.strip() and not line.strip().startswith("File ")
    ]
    for text in reversed(quoted):
        owners = [index for index, source in sources
                  if text in [s.strip() for s in source.splitlines()]]
        if len(owners) == 1:
            return owners[0]
    return None


def run(
    fragments: Sequence[Fragment],
    *,
    sandbox: Any,
    dataset_path: Optional[str] = None,
    dataset_binding: str = "df",
    max_time_sec: int = 30,
) -> FragmentRun:
    """Compose and execute. The composed program lives only for this call.

    `sandbox` is an `ExecutionSandbox` — the SAME one every other execution
    goes through. A second execution path here would be a second place for the
    resource caps, the deny-list and the audit guard to be got wrong, and the
    one that nobody remembers to update.
    """
    composition = compose(
        fragments, dataset_binding=dataset_binding, dataset_path=dataset_path)
    result = sandbox.execute_python(
        composition.source, dataset_path=dataset_path, max_time_sec=max_time_sec)

    ok = bool(getattr(result, "success", False))
    stdout = str(getattr(result, "stdout", "") or "")
    error = str(getattr(result, "stderr", "") or getattr(result, "error", "") or "")

    failed_stage = _stage_from_traceback(error, ordered_sources(fragments)) if not ok else None
    return FragmentRun(
        ok=ok, stdout=stdout, error=error,
        failed_stage=failed_stage, stages=len(fragments),
    )


def _has_import(source: str) -> bool:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        # Unparseable is not "no import"; refuse rather than admit it.
        return True
    return any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(tree))
