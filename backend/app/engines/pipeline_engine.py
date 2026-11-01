"""Pipelines — repeatable investigations that run inside Labrynn.

The distinction this module exists to enforce
---------------------------------------------
An Investigation asks "figure this out". A Pipeline says "I have figured it out;
now do it again every time new data arrives."

A pipeline is deliberately NOT a Python script. A script is a thing you take
somewhere else and run; the moment Labrynn hands one over, everything the
harness contributes — the sandbox and its limits, the evidence ledger, the
anti-hallucination gate, multiplicity correction, lineage, versioning — is left
behind, and what the user actually has is a bare correlation with none of the
machinery that made it trustworthy.

So a pipeline is stored as a SEQUENCE OF CAPABILITY INVOCATIONS in the database.
Each step names a capability from the registry and its arguments. Executing one
means dispatching those steps through the same registry, sandbox and gate that a
live investigation uses. There is no artefact you could copy out and `python`.

What IS exportable (and must remain so)
---------------------------------------
Everything the user brought or earned: their source data, the produced datasets,
the results, the figures, the reports, the citations. A user must never feel
their DATA is hostage — that is the difference between a platform and a trap.
:func:`export_manifest` states this split explicitly rather than leaving it to a
UI to imply.

What is NOT exportable
----------------------
The pipeline definition itself, because it is not a document — it is a
configuration of a runtime the user does not have. Exporting it would produce
either a lie (a script that omits the guarantees) or a useless file.
"""
from __future__ import annotations

import ast
import json
import logging
import math
import pathlib
import re
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Optional

from app.engines import credentials
from app.engines import replay as _replay
from app.engines import run_graph as _run_graph
from app import store
from app.engines.capabilities import (
    CapabilityError,
    CapabilityRegistry,
    get_registry as _registry,
    register_builtins,
)

logger = logging.getLogger("labrynn.pipeline")

# ======================================================================
# FOUR TABLES THAT ARE NOW DERIVED, NOT KEPT
# ======================================================================
# Each of these was a hand-maintained literal here, describing a fact that the
# capability itself already knew. Two tables about one fact eventually
# disagree, and these did: `knowledge_context` declares `project_id` REQUIRED
# in its own schema, is mapped as a promotable tool and is in the replay
# allowlist — and was absent from `_NEEDS_PROJECT`, so the only thing a
# promoted `knowledge_context` step could do at replay time was fail on a
# missing required argument. Nothing was wrong with the capability; the copy
# of the fact that lived here had simply never been updated.
#
# The declarations now live on `Capability` (`replay`, and the input schema),
# next to the function, and these four names are views over them. Every
# existing reader keeps working because the names and types are unchanged.
#
# THE VETTING RATIONALE MOVED WITH THE DATA. Each `replayable=True` in
# `capabilities.register_builtins` carries the reason that capability is safe
# to run unattended — bounded, credential-free, refusing rather than returning
# empty. That argument belongs beside the function it is an argument about.
#
# `tests/test_engine_discovery.py` fails if any of these stops agreeing with
# the registry, and — for the six tables that CANNOT yet be derived, because
# they also describe the fifteen tools that have no capability — it reports
# the disagreement rather than inventing a union nobody vetted.

#: Capabilities a stored pipeline may invoke. Still an allowlist, not a
#: denylist: `Replay.replayable` defaults to False, so a capability registered
#: tomorrow is not schedulable tomorrow.
REPLAYABLE: frozenset[str] = _registry().replayable_ids()

#: Replayable capabilities whose output is TEXT and never a file.
#:
#: `run()` records `node_files[node_id]` only when a step's output carries a
#: `path` — that is the one key a capability uses to name a file it produced —
#: so a node running one of these writes nothing a downstream node can read.
#: Nothing downstream then fails: `_upstream_file` returns None, the step keeps
#: the RUN'S SEED DATASET, and the profile of last month's CSV is filed as the
#: result of reading a guidance page, with the run stored `complete`. That is
#: the exact failure recorded in `run()` below — "completed while publishing the
#: caller's seed dataset instead of the response it had just fetched" — and it
#: reopened the moment a source capability that returns text was registered.
#:
#: `pipeline_graph` reads this to refuse such an edge at DESIGN time, where the
#: user is still deciding, rather than at 3am when the schedule fires. Membership
#: is checkable: neither seam dict has a `path` key, and
#: `test_a_text_source_is_the_one_that_writes_no_file` asserts it.
#: `map_relationships` is one of these and was left out: it returns
#: {status, rows, map, budget, summary, ...} and no `path`, so a graph with a
#: map node feeding a profile node would have profiled the run's SEED dataset
#: and filed it as the map's result. It was harmless only while
#: `pipeline_graph.KIND_CAPABILITIES` offered the capability under no kind —
#: latent, not absent. `test_relationships_wiring` derives membership for it
#: from the capability's own invoked output rather than trusting this literal.
PRODUCES_NO_FILE = frozenset({
    "web_search", "web_read_page", "knowledge_context", "map_relationships",
    "inspect_rows",
})

#: The token a pipeline's dataset argument is stored as. A pipeline exists to
#: run a fixed shape over NEW data, so the dataset can never be a literal in a
#: stored step — including inside generated source text.
DATASET_TOKEN = "${DATASET}"

#: Arguments a stored step may satisfy with a REFERENCE instead of a value.
#: `{real_argument: reference_argument}`.
#:
#: One entry so far, and it is the one the product needed: a node names a model
#: by id, and the id becomes a path at run time and only then.
#:
#: This exists because `_refuse_stale` refuses any step naming a saved
#: artefact, deliberately and with nine extensions covered — the docstring
#: cites a shipped pipeline that scored new rows against a frozen champion
#: nobody had chosen. That guard does not get relaxed. A frozen champion
#: reused BY ACCIDENT and one reused BECAUSE THE USER NAMED IT are different
#: events, and this is what makes the second expressible: the stored row holds
#: an id, never a path, so
#:
#:   - `_unbound_absolute` sees no path, because there is none to see;
#:   - `_refuse_stale` sees no artefact read, for the same reason;
#:   - the path exists only inside `resolved_args`, for the length of one
#:     invoke, and the run records WHICH model it resolved.
REFERENCE_ARGS: dict[str, str] = {"artifact_path": "model_id"}


#: A node that reads its OWN file, rather than the one file the run was given.
#: `${INPUT:<node_id>}`, substituted from the run request exactly as
#: `${DATASET}` is.
#:
#: The token is the whole design. A node could instead store the path it wants
#: — and then `_refuse_stale` refuses the step, correctly: a literal path in a
#: stored row is last month's data on this month's run, which is the silent
#: staleness that guard exists for. So the stored row holds a NAME for an input
#: and the caller supplies the path at run time, which means:
#:
#:   - nothing stored is a path, so there is nothing to go stale;
#:   - a pipeline can be re-run against a different set of files without being
#:     edited, which is the point of a pipeline;
#:   - a token with no supplied input is a refusal that NAMES THE NODE, not a
#:     step that silently reads the run's main dataset instead.
INPUT_TOKEN_PREFIX = "${INPUT:"


def input_token(node_id: str) -> str:
    return f"{INPUT_TOKEN_PREFIX}{node_id}}}"


def input_binding(node_id: str) -> str:
    """The binding name for a per-node input. `bindings` already carries
    "DATASET"; this is the same list, so one mechanism reports both."""
    return f"INPUT:{node_id}"



def resolve_reference(name: str, value: str) -> str:
    """A reference to the thing it names, or raise.

    Resolved through the store, so a model id the caller could not read
    resolves to nothing — the id is not trusted as a path and never becomes
    one by string arithmetic.
    """
    from app import store

    if name != "model_id":
        raise PipelineError(f"unknown reference argument {name!r}")
    row = store.get_model(value)
    if not row:
        raise PipelineError(
            f"no saved model {value!r}. A pipeline that names a model runs against "
            f"that model, so a missing one is a refusal rather than a fallback."
        )
    path = str(row.get("artifactPath") or "")
    if not path:
        raise PipelineError(
            f"model {value!r} has no fitted artefact — it was cross-validated and "
            f"discarded, or it never beat the baseline. Nothing can score with it."
        )
    return path


#: Matches a Windows drive path or a POSIX absolute path anywhere in a string.
#: A stored step containing one is, by definition, pinned to a machine and a
#: moment — it cannot be re-pointed and must not be replayed.
_ABSOLUTE_PATH_RE = re.compile(r"(?:[A-Za-z]:[\\/])|(?:(?<![\w.])/[A-Za-z0-9_.\-]+/)")

#: An https URL a user pasted. Removed BEFORE the path scans below, because
#: `https://api.stlouisfed.org/fred/series` contains `/fred/` and the POSIX
#: half of `_ABSOLUTE_PATH_RE` matched it — so `external_api_fetch`'s only
#: argument read as "a step pinned to one machine" and every source node built
#: on it was refused at save time. `_mentioned_paths` had the same fault from
#: the other side: a URL ending `.json` counted as a stale data file.
#:
#: Deliberately `https://` only, not `://`. `file:///etc/passwd` and
#: `C:\Users\...` must still be seen as what they are, and a scheme-agnostic
#: strip would have hidden exactly those. A URL inside GENERATED CODE is
#: untouched by this: `_stale_data_paths` unions `_code_read_paths`, which
#: reads the syntax tree, so `pd.read_csv('https://…/old.csv')` is still
#: refused as a read of something this run did not produce.
_URL_RE = re.compile(r"https://[^\s\"'<>|\\]+")


def _without_urls(text: str) -> str:
    """`text` with pasted https URLs blanked out, so a URL is not read as a path."""
    return _URL_RE.sub(" ", text)


#: Arguments that hold PROSE, never a path. A question in words is not a file
#: reference, and scanning one for paths refused perfectly good pipelines:
#: `_ABSOLUTE_PATH_RE`'s POSIX half matches the `/churn/` in "how to compute
#: /churn/ rate", so a `web_search` node was refused at SAVE time with a message
#: about re-pointing datasets, quoting the user's own query back at them. Same
#: class as `_URL_RE` above, which exists because a pasted URL is not a path
#: either — and kept narrow for the same reason: every other argument here does
#: name a file, and a wide exemption is how the guard stops guarding.
_PROSE_ARGS = frozenset({"query"})


class PipelineError(RuntimeError):
    """A pipeline could not be built or run."""


class PipelineNotExportable(PermissionError):
    """Raised on any attempt to export a pipeline definition.

    A distinct type, not a generic 403, so the boundary is explicit in code and
    a caller cannot mistake it for a transient failure and retry.
    """


#: Characters that can make up a filesystem path written into an argument or
#: into generated source. Quotes, whitespace and brackets end one.
_PATH_CHARS = r"[^\s\"'`,;()\[\]{}<>|*?\n\r]"

#: Suffixes that make a path a REPLAYABLE-INPUT reference — the thing a replay
#: must re-point. A ``.py`` or ``.png`` in an argument is not a pipeline's input.
#:
#: The model/binary half of this list is not decoration. `joblib`, `pkl` and
#: `npy` were absent, so a step that reloaded LAST QUARTER'S champion
#: (`joblib.load('models/run-f0ab5af1-champion.joblib')`) was stored with
#: `bindings: []`, replayed against this month's rows, and reported `complete`
#: — scoring new data with a frozen model, silently. One such row is in the
#: shipped database (`pl-352fdb5850`).
#:
#: The compression half is not decoration either: `pandas` reads `.gz`, `.zip`,
#: `.bz2`, `.xz` and `.zst` transparently, so `pd.read_csv('archive/last.gz')`
#: is a read of last month's data that an allowlist of "real" data suffixes
#: cannot see — measured, `NOW 3600 ARCHIVE 99`, status `complete`.
_DATA_SUFFIXES = (
    "csv|tsv|psv|txt|dat|parquet|jsonl|ndjson|json|xlsx|xlsm|xls|feather|arrow"
    "|orc|avro|sas7bdat|sav|dta|xpt"
    "|joblib|pkl|pickle|npy|npz|h5|hdf5|hdf|pt|pth|onnx|sqlite|sqlite3|db|duckdb"
    "|gz|bz2|xz|zst|zip|tar|tgz"
)

#: Any data-file path mentioned in an argument or in generated source.
_DATA_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_.\-])" + _PATH_CHARS + r"*\.(?:" + _DATA_SUFFIXES + r")(?![A-Za-z0-9_])",
    re.IGNORECASE,
)

def _dataset_re(name: str) -> re.Pattern:
    """Match any spelling of a path ending in ``name``, prefix included.

    The prefix is the whole point. The old implementation replaced a fixed list
    of five literal spellings of the dataset path; when the agent wrote the
    ordinary relative form ``data/churn.csv`` and the harness held the absolute
    one, only the bare file name matched, the step was stored as
    ``data/${DATASET}``, and every replay expanded it to ``data/C:\\Users\\...``
    and failed at step 0. Matching the directory prefix as part of the token
    removes the whole class: relative, absolute, ``./``-prefixed, forward or
    backslash, doubled backslash, and any number of mentions per argument.

    The lookaround is what keeps ``gchurn.csv`` from being mangled when the
    dataset is ``churn.csv``.
    """
    return re.compile(
        r"(?<![A-Za-z0-9_.\-])"
        r"(?:" + _PATH_CHARS + r"*[\\/])?"
        + re.escape(name)
        + r"(?![A-Za-z0-9_.\-])",
        # Case-folded, because everything it is compared against is:
        # `_norm_path` lowercases and `_DATA_PATH_RE` is IGNORECASE. Without it
        # the CHECKER saw `DATA/CHURN.CSV` (case-insensitively, the run's own
        # dataset on Windows) while the BINDER did not, so the step was refused
        # with a message naming the user's own dataset as a stale file.
        re.IGNORECASE,
    )


#: A dataset token with a directory prefix welded to its front — the shape the
#: OLD binder produced (`data/${DATASET}`) for every pipeline already in the
#: database.
_LEGACY_PREFIXED_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_.\-])(" + _PATH_CHARS + r"*)[\\/]" + re.escape(DATASET_TOKEN)
)


def _norm_path(path: str) -> str:
    """One spelling for one file: forward slashes, no `./`, case-folded.

    `lstrip('./')` — the old body — strips a LEADING RUN of both characters, so
    `../archive/x.csv` normalised to `archive/x.csv` and a path that escapes the
    workspace compared equal to one that does not.
    """
    text = str(path).replace("\\\\", "/").replace("\\", "/").strip().lower()
    while text.startswith("./"):
        text = text[2:]
    return text


def _is_dataset(mentioned: str, dataset_path: Optional[str]) -> bool:
    """Does this path string refer to the RECORDED DATASET — not merely share a name?

    This is the root cause of the whole silent-staleness family. The old code
    used "ends in the dataset's basename" as a proxy for "is the dataset", in
    BOTH directions, and the dataset's own directory — known here, at promotion
    time — was never consulted. So:

      * `archive/churn.csv`, genuinely last year's file, was rebound to the run's
        dataset and a year-over-year comparison silently compared a file with
        itself (`NOW 137 ARCHIVE 137`, status `complete`);
      * `out/churn.csv`, an OUTPUT, was rebound too, so a replay wrote a derived
        frame over the user's input file;
      * a legacy `archive/${DATASET}` row would have its prefix dropped and be
        re-pointed at the run's dataset.

    The sandbox's working directory IS the project workspace, so a relative
    mention resolves under it: `data/churn.csv` names the dataset exactly when
    the recorded absolute path ends with those segments. `archive/churn.csv`
    does not, and never did.
    """
    if not dataset_path:
        return False
    mention, dataset = _norm_path(mentioned), _norm_path(dataset_path)
    return bool(mention) and (dataset == mention or dataset.endswith("/" + mention))


def _repair_legacy_prefix(text: str, dataset_path: Optional[str] = None) -> str:
    """Drop a stranded directory prefix from in front of the token.

    Every pipeline saved before the binder was fixed is stored as
    `data/${DATASET}`, and expanding that gives `data/C:\\Users\\...`. The prefix
    is the directory the OLD file sat in, so where it IS the recorded dataset's
    directory it carries nothing a replay wants and is dropped.

    Where it is not — a hypothetical `archive/${DATASET}` or `out/${DATASET}`,
    which the old binder produced for any directory the agent named — dropping
    it re-points the step at (or writes it over) the run's dataset. That is the
    same wrong proxy as everywhere else, so with a dataset in hand the prefix is
    checked and a foreign one refuses instead. With no dataset in hand (shape
    validation at save time) the prefix is dropped as before; the decision that
    matters is made at run time, where the dataset is known.
    """
    def repair(match: re.Match) -> str:
        prefix = match.group(1)
        if dataset_path is None or _is_dataset(
            f"{prefix}/{Path(dataset_path).name}", dataset_path
        ):
            return DATASET_TOKEN
        raise PipelineError(
            f"the stored path {match.group(0)!r} puts the dataset under {prefix!r}, which is "
            f"not the directory this run's dataset is in. Re-pointing it would read (or "
            f"overwrite) a different file that merely shares a name."
        )

    return _LEGACY_PREFIXED_TOKEN.sub(repair, text)


def _bind_dataset(value: Any, dataset_path: Optional[str]) -> Any:
    """Replace every spelling of the run's dataset path with DATASET_TOKEN.

    Only spellings that really ARE the dataset (:func:`_is_dataset`). An OUTPUT
    that merely shared the basename used to be rewritten too, so
    `df.to_csv('out/churn.csv')` recorded against `data/churn.csv` became
    `to_csv('${DATASET}')` and every replay overwrote the user's input file with
    a derived frame while reporting `complete`. That path is not the dataset, so
    it is not bound; a write that IS the dataset is refused outright at
    promotion, because re-pointing a write destroys whatever it lands on.

    Recurses into lists and dicts: a transform's ``ops`` can name a file too,
    and an op that kept a literal path is a step pinned to last month's data.
    """
    if not dataset_path:
        return value
    if isinstance(value, list):
        return [_bind_dataset(v, dataset_path) for v in value]
    if isinstance(value, dict):
        return {k: _bind_dataset(v, dataset_path) for k, v in value.items()}
    if not isinstance(value, str):
        return value

    def replace(match: re.Match) -> str:
        found = match.group(0)
        return DATASET_TOKEN if _is_dataset(found, dataset_path) else found

    return _dataset_re(Path(dataset_path).name).sub(replace, value)


#: Call names that assemble a path out of pieces. A token inside one of these
#: cannot be verified, because the other pieces are not ours to rewrite.
_JOINERS = ("join", "joinpath")


def _code_token_fault(code: str) -> Optional[str]:
    """Why the dataset token in this generated source cannot be rebound safely.

    Substitution puts a real path where the token is. That is only sound when
    the token IS the whole path: a token welded to a stranded prefix, built by
    concatenation, or sitting inside an f-string produces a path that points
    nowhere — and the step then either crashes or, worse, reads a file that
    happens to exist. Refuse instead.
    """
    if DATASET_TOKEN not in code:
        return None
    code = _repair_legacy_prefix(code)
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return "the generated source does not parse, so its dataset reference cannot be verified"

    def carries_token(node: ast.AST) -> bool:
        return any(
            isinstance(n, ast.Constant) and isinstance(n.value, str) and DATASET_TOKEN in n.value
            for n in ast.walk(node)
        )

    for node in ast.walk(tree):
        # `f"...{DATASET}..."` — the token's braces became a format field, so the
        # path is no longer a literal at all.
        if isinstance(node, ast.Name) and node.id == "DATASET":
            return "the dataset path sits inside an f-string, where it is no longer a literal"
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if DATASET_TOKEN in node.value and node.value != DATASET_TOKEN:
                return (
                    f"the dataset path is embedded in a longer string literal "
                    f"({node.value[:60]!r}); the leftover would be stranded in front of the new path"
                )
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add) and carries_token(node):
            return "the dataset path is built by string concatenation"
        if isinstance(node, ast.Call) and len(node.args) > 1 and carries_token(node):
            name = getattr(node.func, "attr", None) or getattr(node.func, "id", "")
            if name in _JOINERS:
                return f"the dataset path is assembled by {name}()"
    return None


def _token_fault(key: str, value: Any) -> Optional[str]:
    """Why this argument's dataset token cannot be rebound, if it cannot."""
    if isinstance(value, (list, dict)):
        for item in (value.values() if isinstance(value, dict) else value):
            fault = _token_fault(key, item)
            if fault:
                return fault
        return None
    if not isinstance(value, str) or DATASET_TOKEN not in value:
        return None
    value = _repair_legacy_prefix(value)
    if key == "code":
        return _code_token_fault(value)
    if value != DATASET_TOKEN:
        return (
            f"argument {key!r} is {value!r}: the dataset reference was not captured whole, "
            "so the leftover would be stranded in front of the new path"
        )
    return None


def _mentioned_paths(args: dict[str, Any]) -> set[str]:
    """Every data/model path this step names by a literal, normalised.

    A text scan, deliberately: it is the backstop for a call this module does
    not know. What it must not do is report the TEMPLATE a path was built from
    ('%s.csv', or the '.csv' left over from '{}.csv') as the file being read —
    the refusal is right but it names something the user never wrote. Those are
    dropped here because the same path is resolved properly by :func:`_scan_code`
    when it can be, and refused as an unresolvable read when it cannot.
    """
    # URLs out first. A pasted `…/series.json` is not a workspace file that
    # could be left over from last month, and reporting it as a stale read
    # refused every source node that names an endpoint. Prose arguments out for
    # the same reason: "what format is churn.csv" names no file this run could
    # read, and refusing it as a stale read is the same defect one level down.
    text = _without_urls(json.dumps(
        {k: v for k, v in args.items() if k not in _PROSE_ARGS}, default=str))
    out = set()
    for match in _DATA_PATH_RE.finditer(text):
        value = _norm_path(match.group(0))
        stem = value.rsplit("/", 1)[-1].split(".")[0]
        if not stem or _FORMAT_PLACEHOLDER.search(value):
            continue
        out.add(value)
    return out


#: `%s`, `%d`, `%(name)s` — a path being assembled, not a path.
_FORMAT_PLACEHOLDER = re.compile(r"%[-+ #0-9.]*[sdrfgexi]|%\(")


def _stale_data_paths(
    args: dict[str, Any], produced: set[str], bound_inputs: set[str] | None = None,
) -> list[str]:
    """Data files this step names by a literal path that is NOT the dataset.

    This is the silent-staleness case and it is the worst one: the sandbox's cwd
    is the project workspace, so `pd.read_csv('data/train.csv')` still resolves
    on replay — to last month's file — and the run reports `complete`. A path a
    previous step in the same pipeline writes is exempt: that one is regenerated
    from the new data on every run. That exemption is only as good as
    :func:`_written_paths`, which is why that one reads the syntax tree.

    A path the SYNTAX TREE resolves counts as a mention even when the text scan
    cannot see it — `pd.read_csv('%s.csv' % name)` names `stage2.csv` as surely
    as the literal does, and the text scan sees only the template.

    Directory reads are refused in :meth:`PipelineStep.validate` instead, where
    the message can name the pattern and where legacy rows are covered too.
    """
    code = _code_arg(args)
    mentioned = _mentioned_paths(args)
    bound = {_norm_path(token) for token in bound_inputs or set()}
    if code:
        mentioned |= {p for p in _code_read_paths(code)
                      if DATASET_TOKEN.lower() not in p and p not in bound}
    mentioned -= bound
    return sorted(p for p in mentioned if p not in produced)


#: Sentinel: this expression is a FILE OBJECT, not a path. `fh = open('x','w')`
#: then `json.dump(obj, fh)` — the write was already counted at the `open`, and
#: `fh` must not be reported as a destination nobody could resolve.
_HANDLE = object()

#: Sentinel index: the path is the call's RECEIVER, not one of its arguments.
#: `pathlib.Path('data/churn.csv').write_text(...)` puts the destination in
#: front of the dot. Positional-only extraction saw no arguments at all and
#: reported no write; the replay then bound it to the run's dataset and
#: overwrote 28,276 bytes of the user's new input file, reporting `complete`.
_RECEIVER = -1

#: Every keyword a path arrives under in the calls below. pandas alone spells it
#: five ways. A guard that reads positional arguments only is a guard against
#: one spelling in six.
#:
#: `src` is deliberately absent: in `shutil.copy(src=…, dst=…)` the DESTINATION
#: is the write, and a keyword scan that took the first match it recognised
#: would record the source and let the write through.
_PATH_KWARGS = frozenset({
    "path", "path_or_buf", "filepath_or_buffer", "filepath", "file", "filename",
    "fname", "buf", "excel_writer", "io", "path_or_paths", "dst",
    "output_path", "pathname",
})

#: Call name -> index of the argument holding the path. Used against the SYNTAX
#: TREE, never against the text: see :func:`_code_written_paths`.
_WRITE_CALLS: dict[str, int] = {
    # pandas writers — the path is first, whatever it is called.
    "to_csv": 0, "to_parquet": 0, "to_json": 0, "to_excel": 0, "to_feather": 0,
    "to_pickle": 0, "to_hdf": 0, "to_stata": 0, "to_orc": 0, "to_xml": 0,
    "to_html": 0, "to_markdown": 0, "to_latex": 0, "to_string": 0,
    # numpy / matplotlib / keras
    "save": 0, "savez": 0, "savez_compressed": 0, "savetxt": 0, "savefig": 0,
    "tofile": 0, "to_netcdf": 0,
    # joblib.dump(value, filename) / pickle.dump(obj, file) / json.dump(obj, fp)
    "dump": 1,
    # pathlib, where the destination is the receiver
    "write_text": _RECEIVER, "write_bytes": _RECEIVER, "touch": _RECEIVER,
    "unlink": _RECEIVER, "mkdir": _RECEIVER,
    # shutil / os — the DESTINATION is the second argument
    "copy": 1, "copy2": 1, "copyfile": 1, "move": 1, "replace": 1, "rename": 1,
}

#: Names that are only writers when they are qualified by their module.
#: `text.replace('a','b')` and `df.rename(columns=…)` are not file operations.
_MODULE_QUALIFIED: dict[str, frozenset[str]] = {
    "replace": frozenset({"os"}),
    "rename": frozenset({"os"}),
    "copy": frozenset({"shutil"}),
    "copy2": frozenset({"shutil"}),
    "copyfile": frozenset({"shutil"}),
    "move": frozenset({"shutil"}),
}

#: Call name -> index of the argument holding the path, for LOADS.
_READ_CALLS: dict[str, int] = {
    "read_csv": 0, "read_table": 0, "read_parquet": 0, "read_json": 0,
    "read_excel": 0, "read_feather": 0, "read_pickle": 0, "read_hdf": 0,
    "read_stata": 0, "read_orc": 0, "read_xml": 0, "read_html": 0,
    "read_fwf": 0, "read_sas": 0, "read_spss": 0, "read_clipboard": 0,
    "load": 0, "load_npz": 0, "loadtxt": 0, "genfromtxt": 0, "fromfile": 0,
    "imread": 0, "read_text": _RECEIVER, "read_bytes": _RECEIVER,
}

#: Reads that name a DIRECTORY or a pattern rather than a file. There is no
#: literal data path in `glob.glob('archive/*')` at all, so the mention-based
#: stale check could not see it: the replay compared this month's 3,600 rows
#: against a frozen archive and reported `complete`.
_DIR_READ_CALLS: dict[str, int] = {
    "glob": 0, "iglob": 0, "listdir": 0, "scandir": 0, "walk": 0,
    "rglob": 0, "iterdir": _RECEIVER,
}

#: Calls that hand the work to something this module cannot read. A path inside
#: `subprocess.run(['cp', 'a.csv', 'data/churn.csv'])` is a whole string literal
#: in a list, so it binds cleanly to the token and the write is invisible to
#: every call table — the replay then copies over the run's new input file. The
#: sandbox caps RAM and time; it does not stop generated code from shelling out.
#: Treated as an unresolvable write: refused, because what it writes is unknown.
_OPAQUE_CALLS = frozenset({
    "system", "popen", "spawn", "spawnl", "spawnv", "execv", "execvp", "startfile",
    "run", "call", "check_call", "check_output", "Popen", "getoutput", "getstatusoutput",
    "eval", "exec", "compile", "execfile", "sql", "execute", "executemany", "to_sql",
})
#: …except where the same name is an ordinary local call. `run` and `execute`
#: are only opaque when they come from `subprocess`/`os`/a database module.
_OPAQUE_MODULES = frozenset({
    "subprocess", "os", "sp", "sh", "commands", "duckdb", "sqlite3", "sqlalchemy",
    "conn", "con", "cursor", "engine", "db",
})

#: Constructors whose result is a path, and constructors whose result is a file
#: object. Both need naming: the first to follow, the second to stop following.
_PATH_CTORS = frozenset({"Path", "PurePath", "PosixPath", "WindowsPath"})
_HANDLE_CTORS = frozenset({"open", "BytesIO", "StringIO", "TextIOWrapper", "GzipFile"})
#: Receiver-passthrough: these return the same path they were given.
_PATH_PASSTHROUGH = frozenset({
    "resolve", "absolute", "expanduser", "as_posix", "strip", "lstrip", "rstrip",
    "__fspath__",
})


def _call_name(node: ast.Call) -> str:
    return getattr(node.func, "attr", None) or getattr(node.func, "id", "") or ""


def _call_module(node: ast.Call) -> str:
    """`os` in `os.replace(...)`, `os.path` in `os.path.join(...)`, else ""."""
    func = node.func
    if not isinstance(func, ast.Attribute):
        return ""
    value = func.value
    if isinstance(value, ast.Name):
        return value.id
    if isinstance(value, ast.Attribute) and isinstance(value.value, ast.Name):
        return value.value.id
    return ""


def _resolve(node: Any, env: dict[str, Any], depth: int = 0) -> Any:
    """The string this expression evaluates to, `_HANDLE`, or None for unknown.

    None is the important return: "I cannot tell" and "there is no path here"
    are different answers, and treating the first as the second is what let four
    ordinary spellings of a write become invisible.
    """
    if node is None or depth > 8:
        return None
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.Name):
        return env.get(node.id)
    if isinstance(node, ast.JoinedStr):  # f'{d}/churn.csv'
        parts: list[str] = []
        for piece in node.values:
            if isinstance(piece, ast.Constant) and isinstance(piece.value, str):
                parts.append(piece.value)
            elif isinstance(piece, ast.FormattedValue):
                got = _resolve(piece.value, env, depth + 1)
                if not isinstance(got, str):
                    return None
                parts.append(got)
            else:
                return None
        return "".join(parts)
    if isinstance(node, ast.BinOp):
        left = _resolve(node.left, env, depth + 1)
        right = _resolve(node.right, env, depth + 1)
        if isinstance(node.op, ast.Add):  # 'data/' + name
            return left + right if isinstance(left, str) and isinstance(right, str) else None
        if isinstance(node.op, ast.Div):  # Path('data') / 'churn.csv'
            if isinstance(left, str) and isinstance(right, str):
                return left.rstrip("/\\") + "/" + right.lstrip("/\\")
            return None
        if isinstance(node.op, ast.Mod):  # 'data/%s.csv' % stem
            if not isinstance(left, str):
                return None
            values = node.right.elts if isinstance(node.right, ast.Tuple) else [node.right]
            resolved = [_resolve(v, env, depth + 1) for v in values]
            if any(not isinstance(v, str) for v in resolved):
                return None
            try:
                return left % tuple(resolved)
            except (TypeError, ValueError):
                return None
        return None
    if isinstance(node, ast.Call):
        name = _call_name(node)
        if name in _HANDLE_CTORS:
            return _HANDLE
        if name in _PATH_CTORS:
            pieces = [_resolve(a, env, depth + 1) for a in node.args]
            if not pieces or any(not isinstance(p, str) for p in pieces):
                return None
            return "/".join(p.strip("/\\") if i else p.rstrip("/\\")
                            for i, p in enumerate(pieces))
        if name in _JOINERS:  # os.path.join('data','churn.csv') / p.joinpath(x)
            pieces = []
            if name == "joinpath" and isinstance(node.func, ast.Attribute):
                pieces.append(_resolve(node.func.value, env, depth + 1))
            pieces += [_resolve(a, env, depth + 1) for a in node.args]
            if not pieces or any(not isinstance(p, str) for p in pieces):
                return None
            return "/".join(p.strip("/\\") if i else p.rstrip("/\\")
                            for i, p in enumerate(pieces))
        if name == "format" and isinstance(node.func, ast.Attribute):
            base = _resolve(node.func.value, env, depth + 1)
            args = [_resolve(a, env, depth + 1) for a in node.args]
            kwargs = {k.arg: _resolve(k.value, env, depth + 1)
                      for k in node.keywords if k.arg}
            if not isinstance(base, str) or any(not isinstance(a, str) for a in args) \
                    or any(not isinstance(v, str) for v in kwargs.values()):
                return None
            try:
                return base.format(*args, **kwargs)
            except (IndexError, KeyError, ValueError):
                return None
        if name in ("str", "fspath") and node.args:
            return _resolve(node.args[0], env, depth + 1)
        if name in _PATH_PASSTHROUGH and isinstance(node.func, ast.Attribute):
            return _resolve(node.func.value, env, depth + 1)
        return None
    return None


def _const_env(tree: ast.AST) -> dict[str, Any]:
    """Every name in this source that is bound to a knowable path.

    A path put in a variable one line earlier is the second-most ordinary way to
    write a file (`p = 'data/churn.csv'` … `df.to_csv(p)`), and it was invisible:
    the argument was a `Name`, which yields no literal, so the step reported no
    write and the replay overwrote the run's input.

    A name bound twice to different things, or bound by anything that is not a
    simple assignment (a loop target, a walrus, an augmented assign, a `with …
    as`), maps to None — UNKNOWN, not absent.
    """
    env: dict[str, Any] = {"DATASET_PATH": DATASET_TOKEN}

    def bind(name: str, value: Any) -> None:
        if name in env and env[name] != value:
            env[name] = None
        else:
            env[name] = value

    nodes = sorted(
        (n for n in ast.walk(tree)
         if isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr,
                           ast.For, ast.AsyncFor, ast.withitem, ast.comprehension,
                           ast.FunctionDef, ast.AsyncFunctionDef))),
        key=lambda n: getattr(n, "lineno", 0),
    )
    for node in nodes:
        if isinstance(node, ast.Assign):
            value = _resolve(node.value, env)
            for target in node.targets:
                if isinstance(target, ast.Name):
                    bind(target.id, value)
                else:
                    for sub in ast.walk(target):
                        if isinstance(sub, ast.Name):
                            bind(sub.id, None)
        elif isinstance(node, (ast.AnnAssign, ast.NamedExpr)):
            if isinstance(node.target, ast.Name):
                bind(node.target.id, _resolve(node.value, env))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = node.args
            for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs,
                        args.vararg, args.kwarg):
                if arg is not None:
                    bind(arg.arg, None)
        elif isinstance(node, ast.withitem):
            # `with open('out.json','w') as f:` — `f` is the file object the
            # `open` already counted, not an unknown destination. Without this
            # the `json.dump(obj, f)` on the next line reads as a write nobody
            # can resolve, and the commonest way to write a file in Python
            # becomes a refusal.
            value = _resolve(node.context_expr, env)
            if isinstance(node.optional_vars, ast.Name):
                bind(node.optional_vars.id, value if value is _HANDLE else None)
            elif node.optional_vars is not None:
                for sub in ast.walk(node.optional_vars):
                    if isinstance(sub, ast.Name):
                        bind(sub.id, None)
        else:  # for-target, comprehension target, augmented assign
            target = getattr(node, "target", None) or getattr(node, "optional_vars", None)
            for sub in ast.walk(target) if target is not None else ():
                if isinstance(sub, ast.Name):
                    bind(sub.id, None)
    return env


def _path_arg(node: ast.Call, index: int) -> Any:
    """The expression holding this call's path — keyword, positional or receiver."""
    for keyword in node.keywords:
        if keyword.arg in _PATH_KWARGS:
            return keyword.value
    if index == _RECEIVER:
        return node.func.value if isinstance(node.func, ast.Attribute) else None
    if 0 <= index < len(node.args):
        return node.args[index]
    return None


def _open_modes(node: ast.Call, index: int) -> list[str]:
    """Every mode string this `open()` was given, positionally or by keyword.

    `index` says where the PATH is: `open(path, 'w')` puts the mode second,
    `Path(path).open('w')` puts it first, and reading `args[1:]` for both saw no
    mode at all on the second — so a write was recorded as a read and the
    pathlib spelling went on clobbering the input after every other one was shut.
    """
    modes = [a.value for a in node.args[(1 if index == 0 else 0):]
             if isinstance(a, ast.Constant) and isinstance(a.value, str)]
    modes += [k.value.value for k in node.keywords
              if k.arg == "mode" and isinstance(k.value, ast.Constant)
              and isinstance(k.value.value, str)]
    return modes


class _CodePaths:
    """What one script reads and writes, and what it would not say."""

    __slots__ = ("reads", "writes", "dir_reads", "unknown_write", "unknown_read")

    def __init__(self) -> None:
        self.reads: set[str] = set()
        self.writes: set[str] = set()
        self.dir_reads: set[str] = set()
        self.unknown_write: Optional[str] = None
        self.unknown_read: Optional[str] = None


@lru_cache(maxsize=512)
def _scan_code(code: str) -> _CodePaths:
    """Every path this source reads or writes, in every spelling, one pass.

    Called three times per step per run, so the parse is cached on the source
    text; the source of a stored step never changes.

    CEILINGS, stated as they are rather than narrower:

    * It resolves constants, names bound to constants in the same script,
      f-strings, `%`, `.format()`, `os.path.join`, `Path(...) / x` and receiver
      chains. Anything else — a path from a function argument, a loop variable,
      a value read out of another file — is UNKNOWN, and unknown is refused by
      :meth:`PipelineStep.validate`, not ignored. That refusal is fail-closed,
      so an honest step that computes its own path is refused too. That is a
      deliberate trade: the alternative shipped four times as a silent
      overwrite.
    * The call tables are an allowlist of names. A writer this module has never
      heard of (a database driver, a C extension, `subprocess`) is invisible to
      both halves; :func:`_mentioned_paths`'s text scan is the backstop, and it
      only sees literals.
    * `if False: df.to_csv(...)` is still a Call. Whether a write EXECUTES is
      not decidable here, which is why `PipelineEngine.run` re-checks the file
      itself.
    """
    found = _CodePaths()
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return found
    env = _const_env(tree)

    def record(node: ast.Call, index: int, bucket: set[str], kind: str) -> None:
        arg = _path_arg(node, index)
        if arg is None:
            return
        value = _resolve(arg, env)
        if isinstance(value, str):
            normalised = _norm_path(value)
            if normalised:
                bucket.add(normalised)
        elif value is _HANDLE:
            return  # already counted where the handle was opened
        else:
            where = f"{_call_name(node)}(...) on line {getattr(node, 'lineno', 0)}"
            if kind == "write" and found.unknown_write is None:
                found.unknown_write = where
            elif kind == "read" and found.unknown_read is None:
                found.unknown_read = where

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _call_name(node)
        allowed = _MODULE_QUALIFIED.get(name)
        if name in _OPAQUE_CALLS and (
            _call_module(node) in _OPAQUE_MODULES
            or (name in ("system", "popen", "startfile", "eval", "exec", "execfile")
                and not isinstance(node.func, ast.Attribute))
        ):
            found.unknown_write = found.unknown_write or (
                f"{name}(...) on line {getattr(node, 'lineno', 0)}")
            continue
        if name == "open":
            # `open(...)`, `open(file=…, mode='w')` and `Path(...).open('w')`.
            # Which one by whether the RECEIVER is a path: `Path('a.csv').open`
            # holds it in front of the dot, `io.open('a.csv')` does not, and
            # treating every dotted `open` as receiver-based made `io.open` an
            # unresolvable write — a refusal for ordinary code.
            index = 0
            if isinstance(node.func, ast.Attribute) and isinstance(
                _resolve(node.func.value, env), str
            ):
                index = _RECEIVER
            if any(m[:1] in ("w", "a", "x", "+") or "+" in m
                   for m in _open_modes(node, index)):
                record(node, index, found.writes, "write")
            else:
                record(node, index, found.reads, "read")
            continue
        if name in _WRITE_CALLS and (allowed is None or _call_module(node) in allowed):
            record(node, _WRITE_CALLS[name], found.writes, "write")
        if name in _READ_CALLS:
            record(node, _READ_CALLS[name], found.reads, "read")
        if name in _DIR_READ_CALLS and (
            name not in ("glob", "rglob") or node.args or isinstance(node.func, ast.Attribute)
        ):
            arg = _path_arg(node, _DIR_READ_CALLS[name])
            value = _resolve(arg, env) if arg is not None else None
            if isinstance(value, str) and value:
                base = value
                if name in ("glob", "rglob") and isinstance(node.func, ast.Attribute):
                    receiver = _resolve(node.func.value, env)
                    if isinstance(receiver, str):
                        base = receiver.rstrip("/\\") + "/" + value.lstrip("/\\")
                found.dir_reads.add(_norm_path(base))
            elif value is not _HANDLE:
                found.unknown_read = found.unknown_read or (
                    f"{name}(...) on line {getattr(node, 'lineno', 0)}")
    return found


def _code_written_paths(code: str) -> set[str]:
    """Paths this SOURCE actually writes — from the syntax tree, not the text.

    The old implementation ran a regex over `json.dumps(args)`, so a `to_csv`
    that never executes granted the exemption anyway. Both of these disarmed the
    stale-data guard for `stage2.csv` and let a downstream step read LAST RUN'S
    copy of it while the run reported `complete`::

        # later we will df.to_csv('stage2.csv')     <- a comment
        \"\"\"we df.to_csv('stage2.csv') elsewhere\"\"\"  <- a docstring

    A comment is not a node and a docstring is a Constant, not a Call, so
    parsing removes that whole class. A write inside a branch that does not run
    is still a Call and cannot be judged statically — `PipelineEngine.run`
    therefore checks at replay time that the file was actually regenerated.

    Every spelling, not one. The positional string constant was the only form
    this function could see, so `to_csv(path_or_buf=…)`, a path held in a
    variable, `open(file=…, mode='w')` and `Path(…).write_text()` all reported
    NO WRITE — and a replay then bound them to the run's dataset and wrote over
    the user's new input file while reporting `complete`.
    """
    return set(_scan_code(code).writes)


def _code_read_paths(code: str) -> set[str]:
    """Paths this source READS. The mirror of :func:`_code_written_paths`.

    Needed because "this step writes it" exempts a path from the stale check —
    correct for a pure output, wrong when the same step also reads it. Reading a
    file nobody produced this run is reading history, whether or not the step
    goes on to overwrite it.

    Positional-only here was the same hole in the other direction:
    `read_csv(filepath_or_buffer='stage2.csv')` followed by
    `to_csv('stage2.csv')` claimed the "this step regenerates it" exemption and
    read LAST RUN's leftover, `complete`.
    """
    return set(_scan_code(code).reads)


def _code_dir_reads(code: str) -> set[str]:
    """Directories and glob patterns this source reads."""
    return set(_scan_code(code).dir_reads)


def _code_arg(args: dict[str, Any]) -> Optional[str]:
    """This step's generated source, if it has any."""
    value = args.get("code")
    return value if isinstance(value, str) else None


def _unresolved_write(args: dict[str, Any]) -> Optional[str]:
    """A write whose destination cannot be known, or None.

    "I could not tell" and "there is nothing there" are different answers. A
    write to a path this module cannot resolve might be a write to the run's
    dataset, and the old code recorded it as no write at all — which is what
    made the overwrite silent. Refuse instead.
    """
    code = _code_arg(args)
    return _scan_code(code).unknown_write if code else None


def _unresolved_read(args: dict[str, Any]) -> Optional[str]:
    """A read whose source cannot be known, or None. The mirror of the above."""
    code = _code_arg(args)
    return _scan_code(code).unknown_read if code else None


def _write_targets(args: dict[str, Any]) -> set[str]:
    """Every path this step writes, whether or not it also reads it.

    Nothing in here may be BOUND: an output that happens to share the dataset's
    basename used to become `${DATASET}`, so a replay wrote a derived frame over
    the user's input file and called the run `complete`.
    """
    out = {_norm_path(str(v)) for k, v in args.items()
           if k.endswith("output_path") and isinstance(v, str)}
    code = _code_arg(args)
    if code:
        out |= _code_written_paths(code)
    return {p for p in out if p}


def _read_targets(args: dict[str, Any]) -> set[str]:
    code = _code_arg(args)
    return {p for p in _code_read_paths(code) if p} if code else set()


def _written_paths(args: dict[str, Any]) -> set[str]:
    """Paths this step REGENERATES: written, and not also read back.

    Only these earn the stale-data exemption. A path the same step reads is an
    input however it is rewritten afterwards, and reading a file this run did
    not produce is reading history.

    A step whose READS cannot all be resolved earns no exemption at all: it may
    be reading back any of the files it writes, and granting the exemption on a
    read this module could not see is exactly how a step came to print
    `READ LAST RUN STAGE2 ROWS 999` under a `complete` run.
    """
    code = _code_arg(args)
    if code and _scan_code(code).unknown_read:
        return set()
    return _write_targets(args) - _read_targets(args)


#: Argument slots a `${NAME}` credential reference may sit in, and nothing
#: wider. Both are arguments `_external_api_fetch` promises never to echo — not
#: into its return value, not into the provenance sidecar it writes to disk,
#: not into a refusal sentence.
#:
#: This is a rule about STORAGE, so it is enforced where a step is stored and
#: replayed rather than at the call: `credentials.resolve_references` walks a
#: step's WHOLE args dict by design (the runtime's unit is the dict, not one
#: field of it), so a `${NAME}` pasted into `url` became the real key and was
#: then written verbatim into the step's output, into `provenance.url` on disk,
#: and into the run summary that GET /api/pipelines/{id}/runs serves forever.
#: Measured: KEY IN RUN RECORD True, KEY IN SIDECAR True, KEY IN DB RUN ROW
#: True. The same hazard applies to `code` — a reference resolved into
#: generated source reaches the sandbox's stdout and stderr.
CREDENTIAL_ARGS = frozenset({"headers", "params"})

#: Arguments the RUNTIME owns. A stored node must not name them: `project_id`
#: is the workspace boundary (for `signal_publish` it is the ONLY cross-
#: workspace guard) and `run_id` is the link from a published figure back to
#: the run that computed it. `run()` assigns both unconditionally; this refusal
#: exists so an agent that writes one is told, rather than having its value
#: silently discarded — or, before the assignment was made unconditional,
#: silently honoured: a proj-a node with `project_id: 'proj-b'` published v1
#: into proj-b's signal and wrote files into proj-b's `data/`.
#: `output_root` joins them for the same reason plus a measured one. It is the
#: directory a relative `output_path` resolves against, and the LIVE run takes it
#: from the agent loop (the workspace root it resolved `path` against). A stored
#: node carried no such argument, so a replay resolved against the SOURCE FILE'S
#: directory instead: a node that wrote `data/x.csv` live wrote `data/data/x.csv`
#: on replay. The stale guard keys off the DECLARED `output_path`
#: (`_write_targets` -> `produced`), so the next node reading `data/x.csv` was
#: refused by `_refuse_stale` and the pipeline errored "was supposed to write and
#: did not". Loud, and still broken.
RUNTIME_ARGS = frozenset({"project_id", "run_id", "output_root"})


def _credential_reference_outside_the_vault_slots(args: dict[str, Any]) -> Optional[str]:
    """The first argument holding a `${NAME}` it is not allowed to hold.

    `${DATASET}` matches `credentials._REFERENCE` too and is the runtime's own
    token, so it is excluded by name rather than by a second pattern. An
    `${INPUT:<node>}` token carries a colon and cannot match.
    """
    for key, value in args.items():
        if key in CREDENTIAL_ARGS:
            continue
        text = value if isinstance(value, str) else json.dumps(value, default=str)
        for match in credentials._REFERENCE.finditer(text):
            if match.group(1) != "DATASET":
                return f"{key} holds {match.group(0)}"
    return None


def _unbound_absolute(args: dict[str, Any]) -> Optional[str]:
    """The first argument still carrying an absolute path, if any."""
    for key, value in args.items():
        if key in _PROSE_ARGS:
            continue
        if isinstance(value, str) and _ABSOLUTE_PATH_RE.search(_without_urls(value)):
            return f"{key}={value[:160]}"
        if isinstance(value, (list, dict)):
            text = json.dumps(value, default=str)
            if _ABSOLUTE_PATH_RE.search(_without_urls(text)):
                return f"{key}={text[:160]}"
    return None


@dataclass
class PipelineStep:
    """One capability invocation. Not code — a call the runtime dispatches."""

    capability: str
    args: dict[str, Any] = field(default_factory=dict)
    label: str = ""
    #: Tokens this step expects the runtime to substitute, e.g. ["DATASET"].
    bindings: list[str] = field(default_factory=list)
    #: Which NODE of the designed graph this step came from, when it came from
    #: one. `to_steps` writes these so a run's log can be read back against the
    #: graph the user drew rather than a flat list they never saw — and
    #: `from_dict` dropped all three, which made them decoration. Empty for a
    #: pipeline promoted from an investigation, which has no graph.
    node_id: str = ""
    node_kind: str = ""
    #: The nodes this one takes its data FROM, straight off the designed graph.
    #: Carried because the dataflow lived only in the graph: `to_steps` flattens
    #: to an ordered list, and the engine then had no way to know that `pub`
    #: works on what `spot` produced — so every step that was not given its own
    #: file was handed the run's SEED dataset. A graph `fetch -> publish` then
    #: published a figure read out of the caller's csv, `complete`, with nothing
    #: to do with the response it had just fetched. Empty for a pipeline
    #: promoted from an investigation, which has no graph.
    needs: list[str] = field(default_factory=list)
    #: Credential NAMES this node needs. Names only, never values — the vault
    #: is the only thing that holds a value. Carried so a run can report what
    #: it would have needed; nothing injects them yet, and
    #: `test_credentials.py` is where that promise lives.
    credentials: list[str] = field(default_factory=list)

    def validate(self) -> None:
        if self.capability not in REPLAYABLE:
            raise PipelineError(
                f"'{self.capability}' is not replayable in a pipeline. "
                f"Allowed: {sorted(REPLAYABLE)}"
            )
        runtime_owned = sorted(RUNTIME_ARGS & set(self.args))
        if runtime_owned:
            raise PipelineError(
                f"step '{self.label or self.capability}' names {runtime_owned[0]!r}, which "
                "the RUN supplies and a stored node may not set. project_id is the "
                "workspace boundary — a node that could name another workspace could "
                "publish into its signals and write into its data directory — and run_id "
                "is a published figure's only link back to the run that computed it, and "
                "output_root is the workspace directory a relative output_path lands in, "
                "which only the run knows. "
                f"Remove {runtime_owned[0]!r} from this step's arguments."
            )
        held = _credential_reference_outside_the_vault_slots(self.args)
        if held:
            raise PipelineError(
                f"step '{self.label or self.capability}' {held}: a credential reference is "
                "only allowed in " + " or ".join(sorted(CREDENTIAL_ARGS)) + ", because "
                "those are the only arguments never written into the run record, the "
                "provenance sidecar or an error message. Resolved anywhere else the real "
                "key lands in the payload GET /api/pipelines/{id}/runs serves. Move it: "
                "headers={\"Authorization\": \"Bearer ${NAME}\"} for a bearer token, or "
                "params={\"api_key\": \"${NAME}\"} for query-string auth, which is how "
                "FRED authenticates. Ordinary query parameters stay in the url."
            )
        # `_ABSOLUTE_PATH_RE`'s POSIX half matches the `/fred/` inside an http
        # URL, because `_URL_RE` strips https only — deliberately, so
        # `file:///etc/passwd` is still seen as what it is. Without this the
        # refusal for a pasted http address was "pinned to one machine", which
        # names the wrong rule and so tells the user nothing they can act on.
        for key, value in self.args.items():
            if key != "url" or not isinstance(value, str) or not value.strip():
                continue
            if not value.strip().lower().startswith("https://"):
                raise PipelineError(
                    f"step '{self.label or self.capability}' fetches a url that is not "
                    "https. Only https is accepted: this request carries the node's "
                    "credentials, and file:// and http:// would read the machine Labrynn "
                    "runs on or send the key in clear text. Paste the https address the "
                    "platform publishes."
                )
        # A step whose dataset could not be turned into a token is pinned to one
        # file on one machine. Replaying it against "this month's data" would
        # read LAST month's and report success — a silent wrong answer, which is
        # worse than an error. Refuse at save time and again at run time.
        stranded = _unbound_absolute(self.args)
        if stranded:
            raise PipelineError(
                f"step '{self.label or self.capability}' still contains an absolute path "
                f"({stranded}). A step whose input cannot be re-pointed is not replayable: "
                "running it on new data would silently use the old file. Reference the "
                f"dataset as {DATASET_TOKEN}, or use paths relative to the workspace."
            )
        # A token that is not the WHOLE path cannot be substituted: whatever is
        # welded to it survives into the new path. Refuse loudly — the
        # alternative is a step that runs and reads the wrong file.
        for key, value in self.args.items():
            fault = _token_fault(key, value)
            if fault:
                raise PipelineError(
                    f"step '{self.label or self.capability}' cannot be re-pointed at new data: "
                    f"{fault}. Read the dataset from a plain path argument instead of "
                    "assembling one."
                )
        # A write whose destination cannot be resolved is a write that MIGHT be
        # to the run's dataset, and the check that refuses that (`_write_targets`
        # ∩ dataset) can only see destinations it can resolve. Recording an
        # unresolvable one as "no write" is failing open: it is how a replay
        # came to overwrite the user's new input file and report `complete`.
        # Checked here rather than only at promotion so rows saved before this
        # existed are checked too — `run()` calls `validate()` on every step.
        unresolved = _unresolved_write(self.args)
        if unresolved:
            raise PipelineError(
                f"step '{self.label or self.capability}' writes to a path this harness cannot "
                f"resolve ({unresolved}). A replay cannot check an unknown destination against "
                "the run's input file, and a write that lands on the input destroys it while "
                "the run reports success. Write to a literal path, or to a name assigned a "
                "literal earlier in the same script."
            )
        # A directory or a pattern is never something an earlier step of this
        # pipeline produced, so reading one is reading whatever is in there —
        # last month's files included. `glob.glob('archive/*')` names no data
        # file at all, which is why the literal-mention check could not see it.
        directories = sorted(_code_dir_reads(_code_arg(self.args) or ""))
        if directories:
            raise PipelineError(
                f"step '{self.label or self.capability}' reads the directory "
                f"{directories[0]!r} rather than a named file. Whatever is in there on the day "
                "is what the replay will read — last month's files included — and the run "
                "would report success. Name the file this step needs, or write it in an "
                "earlier step of this pipeline."
            )
        # The same rule the other way round. A read whose path cannot be
        # resolved cannot be checked against "the dataset, or a file an earlier
        # step of this run wrote", and the sandbox's working directory is the
        # same workspace every run — so an unidentifiable read is how a replay
        # answers with last month's file and reports `complete`. Reading a
        # DIRECTORY of history in a loop is the same defect with a different
        # spelling, and it is the one that produced `NOW 3600 ARCHIVE 99`.
        unresolved_read = _unresolved_read(self.args)
        if unresolved_read:
            raise PipelineError(
                f"step '{self.label or self.capability}' reads from a path this harness cannot "
                f"resolve ({unresolved_read}), so it cannot be checked against this run's "
                "dataset or against what an earlier step produced. On replay that name still "
                "resolves — to whatever was left there — and the run would report success on "
                "stale data. Read a literal path, or a name assigned a literal in the same "
                "script."
            )

    def resolved_args(
        self,
        dataset_path: Optional[str],
        inputs: Optional[dict[str, str]] = None,
    ) -> dict[str, Any]:
        """This step's arguments with the dataset bound in.

        Substitution is by TOKEN, everywhere it appears — including inside a
        generated script's source text. The old code assigned the new path only
        to arguments literally named `file_path`/`dataset_path`, and the only
        step that did real work was `sandbox_execute_python`, whose argument is
        `code`. So a pipeline built on a 600-row file, re-run against a 50-row
        file, reported status "complete" and stdout "ROWS 600".
        """
        # References resolve HERE and nowhere earlier. `_refuse_stale` has
        # already run by this point, so it judged a step holding an id and not
        # a path — which is the whole reason a named model is expressible while
        # a literal artefact path is still refused.
        if not self.bindings:
            return self._dereferenced(dict(self.args))

        # A per-node input is named, so its absence names the node. "no dataset
        # was given" would be true and useless on a pipeline whose nodes read
        # four different files.
        supplied = dict(inputs or {})
        own = [b for b in self.bindings if b.startswith("INPUT:")]
        for binding in own:
            node = binding.split(":", 1)[1]
            if not supplied.get(node):
                raise PipelineError(
                    f"step '{self.label or self.capability}' reads its own input and none "
                    f"was given for node {node!r}. Choose a file for it, or let it read "
                    f"the run's dataset instead."
                )

        if "DATASET" in self.bindings and not dataset_path:
            raise PipelineError(
                f"step '{self.label or self.capability}' binds {self.bindings} but no dataset "
                "was given for this run."
            )

        # Forward slashes, always. `C:\Users\...` substituted into a NON-raw
        # Python literal is a broken escape — `\U` alone is a SyntaxError — and
        # the step then failed at import time while the run reported `complete`.
        # Windows, pandas and pathlib all accept `C:/Users/...`.
        posix_path = (dataset_path or "").replace("\\", "/")
        # Per-node inputs get the same treatment: forward slashes, because a
        # Windows path substituted into a non-raw Python literal is a broken
        # escape and the step then failed at import time while the run reported
        # `complete`.
        posix_inputs = {
            node: str(path).replace("\\", "/") for node, path in supplied.items()
        }

        def sub(value: Any) -> Any:
            if isinstance(value, str):
                # The dataset IS known here, so a stranded prefix is checked
                # against its real directory rather than dropped on faith.
                out_value = _repair_legacy_prefix(value, dataset_path or "").replace(
                    DATASET_TOKEN, posix_path)
                for node, path in posix_inputs.items():
                    out_value = out_value.replace(input_token(node), path)
                return out_value
            if isinstance(value, list):
                return [sub(v) for v in value]
            if isinstance(value, dict):
                return {k: sub(v) for k, v in value.items()}
            return value

        out = {k: sub(v) for k, v in self.args.items()}
        # Both tokens. The check existed for `${DATASET}` only, so an
        # unsubstituted `${INPUT:...}` would have reached the sandbox as a
        # literal string in a path argument — a file-not-found at best, and a
        # created file named `${INPUT:x}` at worst.
        blob = json.dumps(list(out.values()), default=str)
        for token in (DATASET_TOKEN, INPUT_TOKEN_PREFIX):
            if token in blob:
                raise PipelineError(
                    f"step '{self.label or self.capability}' still contains {token} "
                    "after substitution."
                )
        return self._dereferenced(out)

    def _dereferenced(self, args: dict[str, Any]) -> dict[str, Any]:
        """Reference arguments replaced by what they name.

        The reference is REMOVED once resolved: leaving `model_id` beside
        `artifact_path` would send the capability an argument its schema never
        declared, and `_check_arguments` refuses those — correctly.
        """
        out = dict(args)
        for real, ref in REFERENCE_ARGS.items():
            value = out.pop(ref, None)
            if value in (None, ""):
                continue
            if out.get(real):
                raise PipelineError(
                    f"step '{self.label or self.capability}' names both {ref} and {real}. "
                    f"One of them is wrong and this run will not guess which."
                )
            out[real] = resolve_reference(ref, str(value))
        return out

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "capability": self.capability, "args": self.args,
            "label": self.label, "bindings": self.bindings,
        }
        # Written back only when present, so a promoted pipeline's stored row
        # does not grow three empty fields describing a graph it never had.
        if self.node_id:
            out["nodeId"] = self.node_id
        if self.node_kind:
            out["nodeKind"] = self.node_kind
        if self.needs:
            out["needs"] = list(self.needs)
        if self.credentials:
            out["credentials"] = list(self.credentials)
        return out

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "PipelineStep":
        return cls(
            capability=str(raw.get("capability") or ""),
            args=dict(raw.get("args") or {}),
            label=str(raw.get("label") or ""),
            bindings=list(raw.get("bindings") or []),
            # Read, not dropped. `to_steps` writes all three and this used to
            # discard them, so the graph a run came from was unrecoverable
            # from the run.
            node_id=str(raw.get("nodeId") or ""),
            node_kind=str(raw.get("nodeKind") or ""),
            needs=list(raw.get("needs") or []),
            credentials=list(raw.get("credentials") or []),
        )


class PipelineEngine:
    """Build, store, version and execute pipelines. Never exports one."""

    # ------------------------------------------------------------------
    # BUILD
    # ------------------------------------------------------------------
    @classmethod
    def from_agent_steps(
        cls,
        project_id: str,
        name: str,
        agent_steps: list[dict[str, Any]],
        *,
        dataset_path: Optional[str] = None,
        run_id: Optional[str] = None,
        skipped_out: Optional[list[str]] = None,
        pre_dropped: Optional[list[str]] = None,
        provenance: Optional[dict[str, Any]] = None,
    ) -> str:
        """Promote a successful investigation into a repeatable pipeline.

        Only steps that SUCCEEDED and are replayable are kept: an investigation
        contains exploration, dead ends and fixed mistakes, and replaying a
        traceback every week is noise, not a pipeline.

        `dataset_path` is the file the investigation ran against. Every mention
        of it — including inside a generated script's source — is rewritten to
        DATASET_TOKEN here, at promotion time, which is the only moment the
        harness knows which literal WAS the dataset. A step that still holds an
        absolute path afterwards is dropped with its reason recorded, because a
        step that cannot be re-pointed is not a pipeline step.

        Those drops are not silent any more, and that sentence used to be FALSE
        of the largest drop class in this function. It described the ONE drop
        that raises `PipelineError`; the two `continue`s above it — a step that
        failed, and a step whose tool no capability can replay — recorded
        nothing at all. `skipped_out`, when a caller passes a list, receives one
        sentence per dropped step, and the same list is stored on the pipeline.
        Three agent steps went in, two came out, the dropped one was the step
        that computed the answer, and the user was told "saved as a re-runnable
        pipeline" with no mention anywhere that anything was missing — not in
        the API response, not in the stored record, not in the run.

        MEASURED over the 252 stored runs that used a tool, with
        `_TOOL_TO_CAPABILITY` holding 15 of the tool enum's 30 names: 817
        SUCCESSFUL tool steps fell through the unmapped `continue`, and 534 of
        them — `test_hypothesis` 362, `screen_leakage` 172 — are the grounded
        measuring and safety routes. The promotion boundary kept
        `sandbox_execute_python` and discarded the adjusted, stratified and
        leakage-screened work beside it, and reported `droppedStepCount: 0`
        while doing it. On 11 of those runs EVERY promotable step was unmapped,
        so the "No replayable steps" refusal below printed `skipped[:3]` from an
        empty list: the one message whose whole job is to say what went missing
        could not name a single thing.

        `pre_dropped` is for steps the CALLER could not even hand over — the
        HTTP promoter drops a step whose persisted arguments are truncated, and
        that drop happened before this function ran, so it could never reach
        `skipped_out`, the stored `dropped` column or the API's
        `droppedStepCount`. Three steps went in, two came out, the missing one
        computed the answer, and the response said "Every step of the
        investigation is in this pipeline."
        """
        steps: list[PipelineStep] = []
        skipped: list[str] = list(pre_dropped or [])
        produced: set[str] = set()
        for raw in agent_steps:
            tool = str(raw.get("tool") or "")
            label = str(raw.get("thought") or "")[:160]
            where = label or tool or "an unnamed step"
            if not raw.get("ok"):
                # INTENDED, and still reported. Replaying a traceback every week
                # is noise, so a failed step is correctly not promoted -- but
                # "correctly dropped" and "not worth saying" are different
                # facts, and this is the branch a reader reaches when the step
                # that computed the answer failed on its last attempt.
                skipped.append(
                    f"step {where!r} ran {tool or 'no tool'} and FAILED during the "
                    "investigation, so it is not in this pipeline: replaying a traceback "
                    "on a schedule is noise, not a pipeline."
                )
                continue
            args = dict(raw.get("args") or {})
            mapped = _TOOL_TO_CAPABILITY.get(tool)
            if not mapped:
                # NOT A PROPERTY OF THE STEP. This step ran, succeeded, and for
                # the two tools that dominate the class it MEASURED something.
                # What is missing is a registered capability for the tool: a
                # pipeline stores capability invocations, so a tool with no
                # capability has nothing to store. Saying that plainly is the
                # difference between "your analysis could not be made
                # repeatable" (false, and blames the run) and "Labrynn cannot
                # replay this tool yet" (true, and names the gap).
                skipped.append(
                    f"step {where!r} ran {tool or 'no tool'}, which no capability can "
                    "replay, so the pipeline does not contain it. The step SUCCEEDED -- "
                    f"what is missing is a registered capability for {tool or 'it'}, not "
                    "anything about this investigation."
                )
                continue
            capability, arg_map = mapped
            literal = {dest: args[src] for src, dest in arg_map.items() if src in args}
            if capability == "model_train" and literal.get("dataset_path"):
                from app.engines.data_engine import DataEngine
                from app.engines import workspace_tools as wt

                try:
                    source = wt.resolve_in_project(project_id, str(literal["dataset_path"]))
                    declared = DataEngine.profile_file(source).declaredExcludedColumns
                except (OSError, ValueError) as exc:
                    skipped.append(
                        f"step {where!r} trained a model, but its source schema "
                        f"could not be recovered for replay: {exc}"
                    )
                    continue
                literal["exclude_columns"] = sorted(set(
                    list(literal.get("exclude_columns") or []) + declared
                ))
            # Detected BEFORE binding, from the paths the agent actually wrote:
            # afterwards the dataset's spellings are gone and a write to it
            # would be indistinguishable from a write to anything else.
            targets = _write_targets(literal)
            written = _written_paths(literal)
            # WHAT THE RUN SAW THIS STEP WRITE, added to what its arguments
            # imply. `_write_targets` reads `*output_path` arguments and scans
            # generated code, which covers every tool that is TOLD where to
            # write and no tool that DECIDES. `source_fetch` names the file
            # after the URL and `document_read` after the source stem, so their
            # outputs were invisible here and every later step that read one was
            # refused as a stale read: a paper reproduction promoted to a
            # pipeline that read the paper, fetched the data, and dropped all 21
            # analysis steps. Reported by the tool that wrote it rather than
            # re-derived from its naming rule, which would be a second copy of
            # that rule and the one that drifts.
            reported = {
                _norm_path(str(x)) for x in (raw.get("produced") or [])
                if isinstance(x, str) and str(x).strip()
            }
            if reported:
                targets |= reported
                # Only an output the step does not also READ regenerates on
                # replay -- the same rule `_written_paths` applies, applied to
                # the same question.
                written |= reported - _read_targets(literal)
            bound = {k: _bind_dataset(v, dataset_path) for k, v in literal.items()}
            binds = ["DATASET"] if any(
                DATASET_TOKEN in json.dumps(v, default=str) for v in bound.values()
            ) else []
            # `project_id` is not a captured argument, it is the runtime's — a
            # replay for project A must not inherit the project the recording
            # happened in, and PipelineEngine.run supplies it fresh.
            bound.pop("project_id", None)
            step = PipelineStep(capability=capability, args=bound, label=label, bindings=binds)
            try:
                overwritten = sorted(w for w in targets if _is_dataset(w, dataset_path))
                if overwritten:
                    raise PipelineError(
                        f"step '{label or capability}' WRITES {overwritten[0]!r}, which is the "
                        "dataset this investigation ran against. A replay cannot re-point a "
                        "write: it would put derived rows over the new input data and report "
                        "success. Write the result to a different file."
                    )
                step.validate()
                # A VERDICT MAY NOT BE A RECORDING. A reproduction step
                # whose values were submitted inline carries THIS run's
                # numbers, and replaying it would adjudicate them against
                # the paper again and report `reproduced` without having
                # measured anything -- the stale-data failure the check
                # below refuses, arriving through a door it cannot see.
                if (step.capability == "reproduction_check"
                        and not str(bound.get("values_path") or "").strip()):
                    raise PipelineError(
                        f"step '{label or step.capability}' submitted its "
                        "recomputed figures inline, so a replay would "
                        "re-adjudicate THIS run's numbers and report them as "
                        "reproduced without measuring anything. Write the values "
                        "to a file and pass values_path=<that file>, so the "
                        "replay reads what it has just computed."
                    )
                # A step's OWN outputs are not stale inputs to itself.
                stale = _stale_data_paths(bound, produced | written)
                if stale:
                    raise PipelineError(
                        f"step '{label or capability}' reads {stale[0]!r}, which is neither the "
                        "run's dataset nor a file an earlier step writes. On replay the sandbox's "
                        "working directory is the same workspace, so that name would still "
                        "resolve, to the OLD file, and the run would report success on stale "
                        "data. Read the dataset itself, or write the intermediate in an earlier step."
                    )
            except PipelineError as e:
                skipped.append(str(e))
                continue
            produced |= written
            steps.append(step)

        if skipped_out is not None:
            skipped_out.extend(skipped)
        if not steps:
            raise PipelineError(
                "No replayable steps in this investigation. A pipeline needs at least "
                "one successful step that can run unattended."
                + ("  Dropped: " + " | ".join(skipped[:3]) if skipped else "")
            )
        if skipped:
            # "unbindable" was the word while this list held only the steps that
            # raised `PipelineError`. It now also holds failures and tools with
            # no capability, which are dropped for entirely different reasons,
            # so the count is reported without claiming to know which.
            logger.warning(
                "pipeline promotion for %s dropped %d of %d step(s): %s",
                project_id, len(skipped), len(skipped) + len(steps),
                " | ".join(skipped[:3]),
            )
        if run_id:
            # THE LINK BACK TO THE INVESTIGATION. `run_id` was accepted and
            # never read: both callers pass one (`api/pipelines.py` off the
            # wire as `body.runId`, `agent_loop` its own run) and a promoted
            # pipeline still came out with no record of which run produced it,
            # so "where did this come from" was unanswerable from the store.
            #
            # Recorded as `provenance.createdByRunId` rather than as a column
            # of its own, because that is where `engines/provenance` already
            # records it for every other artifact, and `_public_pipeline`
            # already puts `provenance` on the wire. `setdefault`: a caller
            # that stamped its own run wins over this one.
            provenance = dict(provenance or {})
            provenance.setdefault("createdByRunId", run_id)
        pipeline_id = cls.save(project_id, name, steps, dropped=skipped, provenance=provenance)
        # The graph learns that this project produced something. Here rather
        # than in each caller: promotion has two doors (the API and the loop)
        # and a record written at one of them is the gap this codebase has
        # already paid for repeatedly.
        try:
            from app.engines.graph_recorder import GraphRecorder

            recorder = GraphRecorder(project_id, run_id=run_id or "")
            recorder.observe_artifact("pipeline", name,
                                      basis=f"run:{run_id}" if run_id else "promotion")
            recorder.persist()
        except Exception:  # pragma: no cover - a record must not cost the artifact
            logger.warning("pipeline %s not recorded on the graph", pipeline_id, exc_info=True)
        return pipeline_id

    @classmethod
    def save(
        cls,
        project_id: str,
        name: str,
        steps: list[PipelineStep],
        pipeline_id: Optional[str] = None,
        dropped: Optional[list[str]] = None,
        provenance: Optional[dict[str, Any]] = None,
    ) -> str:
        """Persist a new pipeline, or a new VERSION of an existing one.

        Versions are never overwritten. "Why did v2 differ from v1?" is a
        question the user will ask, and it is unanswerable if v1 is gone.
        """
        for step in steps:
            step.validate()

        pid = pipeline_id or f"pl-{uuid.uuid4().hex[:10]}"
        version = store.next_pipeline_version(pid)
        store.save_pipeline(
            pipeline_id=pid,
            project_id=project_id,
            name=name,
            version=version,
            steps=[s.to_dict() for s in steps],
            dropped=dropped or None,
            # WHY this pipeline exists. Passed down from the caller that ran the
            # consent gate rather than re-derived here: a second `consent.gate`
            # call at save time could answer differently from the one that
            # authorised the promotion, and the artifact would carry a
            # provenance its own creation contradicts.
            provenance=provenance,
        )
        logger.info("Saved pipeline %s v%d (%d steps)", pid, version, len(steps))
        return pid

    # ------------------------------------------------------------------
    # RUN
    # ------------------------------------------------------------------
    @classmethod
    def run(
        cls,
        pipeline_id: str,
        *,
        dataset_path: Optional[str] = None,
        version: Optional[int] = None,
        registry: Optional[CapabilityRegistry] = None,
        output_spec: Optional[dict[str, Any]] = None,
        #: Per-node inputs, `{node_id: resolved_path}`. A node that reads its
        #: OWN file takes it from here rather than from `dataset_path`, so one
        #: pipeline can read four different files without being edited.
        #:
        #: RESOLVED paths, like `dataset_path`: the route contains each one
        #: inside the project before this is called. Containment is not this
        #: function's job and must not become it — one containment check, at
        #: the boundary, is the only arrangement that stays true.
        inputs: Optional[dict[str, str]] = None,
        run_id: Optional[str] = None,
        controlled: bool = False,
    ) -> dict[str, Any]:
        """Execute a stored pipeline inside Labrynn.

        Every step goes through the capability registry, so it inherits the same
        sandbox limits, path containment and typed errors a live investigation
        gets. That inheritance is the product: it is what the user cannot take
        with them.

        `output_spec` names the pipeline's ANSWER — which step, which key — and
        puts it in the summary under `outputValue`. Without it a run produces a
        longer log; with it, it produces a value a signal can carry. Extraction
        happens against the RAW step output, before `_summarise` truncates
        anything over 2000 chars, which is otherwise where the number goes.
        """
        record = store.get_pipeline(pipeline_id, version=version)
        if not record:
            raise PipelineError(f"No pipeline {pipeline_id!r}" + (f" v{version}" if version else ""))

        from app.engines.pipeline_config import effective as _effective_config

        # Defaults to stateless when the row predates configuration, so adding
        # this could not change what any existing pipeline is allowed to do.
        cfg = _effective_config(record.get("config"))
        unregistered: list[str] = []

        reg = registry or register_builtins(CapabilityRegistry())
        run_id = run_id or f"plrun-{uuid.uuid4().hex[:10]}"
        started = time.perf_counter()
        # Wall-clock, UTC, ISO-8601. `durationSec` alone cannot answer "when did
        # this last run?", which is the one thing a re-runnable pipeline's
        # history exists to say, and the /pipelines page had a hole where it went.
        started_at = datetime.now(timezone.utc).isoformat()
        results: list[dict[str, Any]] = []
        failed_at: Optional[int] = None
        extracted: Optional[dict[str, Any]] = None

        project_id = record["project_id"]
        # Everything this pipeline claims to regenerate, and what those files
        # look like BEFORE it runs. A leftover from last month and a file this
        # run just produced are indistinguishable by name, and by name was the
        # only way the old code could tell.
        declared = set()
        for raw in record["steps"]:
            declared |= _written_paths(dict(raw.get("args") or {}))
        before = {p: _fingerprint(project_id, p) for p in declared}
        produced: set[str] = set()
        #: node id -> the file that node's step reported writing, and node id ->
        #: the file each step actually READ. The second is what goes in the run
        #: record: "which file did this node read" has to be answerable per node
        #: once a node can read something other than the run's dataset.
        node_files: dict[str, str] = {}
        read_by_node: dict[str, str] = dict(inputs or {})

        def publish_progress(status: str) -> None:
            if controlled:
                store.save_pipeline_progress(run_id, pipeline_id, project_id, {
                    "runId": run_id, "pipelineId": pipeline_id,
                    "projectId": project_id, "version": record["version"],
                    "datasetPath": _workspace_relative(project_id, dataset_path),
                    "status": status, "results": results,
                    "stepsRun": len(results), "stepsTotal": len(record["steps"]),
                    "startedAt": started_at, "finishedAt": None,
                })

        stopped = False
        publish_progress("running")

        for i, raw in enumerate(record["steps"]):
            if controlled:
                while store.get_pipeline_control(run_id) == "paused":
                    publish_progress("paused")
                    time.sleep(0.25)
                if store.get_pipeline_control(run_id) == "stopped":
                    stopped = True
                    break
                publish_progress("running")
            step = PipelineStep.from_dict(raw)
            t0 = time.perf_counter()
            # BOUND BEFORE THE `try`, and this is not a style preference.
            # `args` is built several guards into the block below, so a step
            # that fails on `validate()` or the stale check never binds it --
            # and the recording call in the `except` then raised
            # `UnboundLocalError` OVER the real error, replacing the failure
            # the user needed to see with a crash in the code that exists to
            # write that failure down. The step's own declared arguments are
            # the honest thing to record when resolution never happened: they
            # are what was ASKED FOR, which is exactly what a reader of a step
            # that died before resolution wants.
            args: dict[str, Any] = dict(step.args or {})
            try:
                step.validate()
                # `_stale_data_paths` used to run ONLY inside `from_agent_steps`,
                # so every row saved before that guard landed — the ten in the
                # shipped database, including one that reloads a frozen model —
                # replayed with no stale check at all. It belongs here too: this
                # is the moment a wrong answer would be reported as `complete`.
                writes = _written_paths(step.args)
                cls._refuse_stale(step, produced, writes, project_id, before)
                produced |= writes
                # The whole point of a pipeline is new data through a fixed
                # shape. Substitution is by token, everywhere the token appears
                # — including inside a generated script's source text.
                # DATAFLOW. A node works on what its upstream produced; until
                # this existed nothing carried that from the graph into the run,
                # so a `fetch -> publish` graph either died ("reads its own
                # input and none was given for node 'pub'", because nothing
                # populates `inputs` and the browser sends none) or completed
                # while publishing the caller's seed dataset instead of the
                # response it had just fetched. Both were reported as a
                # successful design: `validate()` returned [] either way.
                #
                # A caller-supplied file still wins — that is the user choosing
                # this node's input by hand. Otherwise the upstream's own output
                # is bound, and when the upstream wrote nothing the step reads
                # the run's dataset exactly as it did before, which is why this
                # cannot change what an existing pipeline does.
                step_inputs = dict(inputs or {})
                step_dataset = dataset_path
                upstream_file = _upstream_file(step, node_files, project_id)
                own = input_binding(step.node_id) if step.node_id else ""
                if upstream_file and own in step.bindings and not step_inputs.get(
                        step.node_id):
                    step_inputs[step.node_id] = upstream_file
                    read_by_node[step.node_id] = upstream_file
                elif upstream_file and "DATASET" in step.bindings:
                    step_dataset = upstream_file
                    read_by_node[step.node_id] = upstream_file
                # A node that PINNED its own file by hand has no binding to
                # fill, and recording the upstream's output as what it read
                # would put a file it never opened in the run record.
                args = step.resolved_args(step_dataset, step_inputs)
                # The vault's way OUT, and the ONLY place a `${NAME}` becomes a
                # key. `resolve_references` was written for exactly this call
                # and had zero callers in `app/` — the vault was complete,
                # hardened, and unreachable in both directions.
                #
                # AFTER `resolved_args`, deliberately. That is where the dataset
                # and per-node inputs are substituted and where `model_id`
                # becomes an artefact path, so this is the one moment the step
                # is fully concrete and about to be invoked. A secret resolved
                # any earlier would exist for longer than the call that needs
                # it, and could be written into a stored row by anything that
                # touched `args` in between.
                args = credentials.resolve_references(record["project_id"], args)
                # ASSIGNED, not defaulted. Node args are agent-authored, and
                # `setdefault` let a node override the very key that scopes it:
                # a proj-a pipeline with `{"project_id": "proj-b", "slug":
                # <b's slug>}` published version 1 into proj-b's signal, and a
                # fetch node wrote its response into proj-b's `data/` — with
                # proj-a's credentials, since resolution uses the RECORD's
                # project. `PipelineStep.validate` refuses such a node at save
                # time; this is the half that also holds for the rows already
                # in the database.
                if step.capability in _NEEDS_PROJECT:
                    args["project_id"] = record["project_id"]
                if step.capability in _NEEDS_RUN_ID:
                    args["run_id"] = run_id
                if step.capability in _NEEDS_OUTPUT_ROOT:
                    from app.engines import workspace_tools as _wt

                    args["output_root"] = str(_wt.project_root(record["project_id"]))
                # A STORED PATH IS WORKSPACE-RELATIVE; A PRECONDITION IS NOT.
                # `registry.invoke` probes `Requires(dataset=True)` by asking
                # `Path(dataset_path).exists()`, which resolves against the
                # PROCESS working directory -- and a capability like
                # `dataset_profile` declares no `project_id`, so the probe has
                # no workspace to resolve against and cannot be given one.
                #
                # The pipeline is the party that knows. Measured on paper 5's
                # pipeline: `document_read` wrote `data/file-p10-table.csv`, the
                # file was on disk, `document_read` returned its path -- and the
                # next step was refused as "dataset path does not exist"
                # because the check ran from the backend's cwd. Resolved here,
                # at the one moment the step is fully concrete, so the
                # precondition asks about the same file the call will open.
                args = _resolve_dataset_args(args, record["project_id"])
                output = reg.invoke(step.capability, **args)
                # A crashed script comes back as a PAYLOAD, not an exception:
                # `sandbox_execute_python` returns `success: False` with the
                # traceback in stderr. The engine used to catch only exceptions,
                # so every pipeline whose analysis raised was stored `complete`.
                if isinstance(output, dict) and output.get("success") is False:
                    raise PipelineError(
                        "the step ran but failed: "
                        + _failure_reason(output.get("stderr") or output.get("error") or "")
                    )
                # A replay's champion used to be written to disk and registered
                # nowhere, so `/saved-models` could not see it and it could not
                # be scored — a model produced by the product, unreachable
                # through the product.
                # Gated on the pipeline's own configuration. Registering a
                # champion is a write into the KNOWLEDGE layer, not a run
                # output: a stateless replay that files one puts a fresh model
                # under the same name every time it runs, and "score with the
                # model" quietly comes to mean "score with whatever last
                # Tuesday's data produced". A pipeline with no stored config
                # defaults to stateless, so this feature cannot retroactively
                # give an already-saved pipeline permission to start writing.
                if step.capability == "model_train":
                    if cfg.register_models:
                        _register_models(run_id, project_id, pipeline_id, output)
                    else:
                        # Said, not silent: the artefact IS on disk, and a user
                        # who later cannot score it deserves to know why.
                        unregistered.append(step.label or step.capability)
                # What this step wrote, for the nodes downstream of it. `path`
                # is the one key a capability uses to name a file it produced.
                if step.node_id and isinstance(output, dict) and output.get("path"):
                    node_files[step.node_id] = str(output["path"])
                # AND INTO `produced`, which is what the next step's stale check
                # consults. See `_OUTPUT_PATH_KEYS`: this fact was already being
                # read one line above and dropped, and the step after it was
                # then refused for reading a file this one had just written.
                produced |= _paths_written_by(output, project_id)
                if output_spec is not None and i == output_spec.get("step"):
                    extracted = _extract_output(output, output_spec)
                results.append({
                    "index": i, "capability": step.capability, "label": step.label,
                    "ok": True, "output": _summarise(output),
                    "artifacts": list(output.get("artifacts") or [])
                    if isinstance(output, dict) else [],
                    "resultKeys": _result_keys(output),
                    "resultValues": _result_values(output),
                    # WHAT THIS STEP STATED, not what it printed. Computed from
                    # the RAW output on purpose: `_summarise` clips at 2000
                    # chars and a result table is the first thing over that
                    # line, so a conclusion read off the stored record would go
                    # missing exactly when the output is big enough to matter.
                    # This is the record the next run diffs against; without it
                    # a replay carries the procedure and drops the finding.
                    "findings": _findings(output),
                    "durationSec": round(time.perf_counter() - t0, 3),
                })
                # INTO THE SAME GRAPH THE AGENT PATH WRITES. This record was
                # already correct about the run; it was silent about the
                # FILES. Three runs of one pipeline wrote three run rows and
                # one artifact, overwritten twice, and nothing could say so.
                # `run_graph` identifies a file by its content, so the second
                # write is a second node and a `supersedes` edge.
                _run_graph.record_pipeline_step(
                    run_id, project_id, seq=i, capability=step.capability,
                    # RESOLVED args to find the files, DECLARED args to store.
                    # `args` has been through `credentials.resolve_references`
                    # by this line and holds live secrets; the comment on that
                    # call says in as many words that a secret must not be
                    # "written into a stored row by anything that touched
                    # `args` in between". This is that anything.
                    args=args, declared=step.args, ok=True, error_class=None,
                    duration_sec=time.perf_counter() - t0,
                    produced=_paths_written_by(output, project_id),
                    label=step.label or "")
                publish_progress("running")
            except CapabilityError as e:
                results.append({
                    "index": i, "capability": step.capability, "label": step.label,
                    "ok": False, "error": e.message, "errorClass": e.error_class.value,
                    "remediation": e.remediation,
                    "durationSec": round(time.perf_counter() - t0, 3),
                })
                # A FAILED STEP IS A NODE TOO. A graph holding only the steps
                # that worked cannot answer "why did this stop", which is the
                # question asked of a failed run.
                _run_graph.record_pipeline_step(
                    run_id, project_id, seq=i, capability=step.capability,
                    args=args, ok=False, error_class=e.error_class.value,
                    duration_sec=time.perf_counter() - t0, produced=(),
                    label=step.label or "")
                failed_at = i
                break
            except Exception as e:  # pragma: no cover - defensive
                results.append({
                    "index": i, "capability": step.capability, "label": step.label,
                    "ok": False, "error": f"{type(e).__name__}: {e}",
                    "errorClass": "ExecutionFailed",
                    "durationSec": round(time.perf_counter() - t0, 3),
                })
                _run_graph.record_pipeline_step(
                    run_id, project_id, seq=i, capability=step.capability,
                    args=args, ok=False, error_class="ExecutionFailed",
                    duration_sec=time.perf_counter() - t0, produced=(),
                    label=step.label or "")
                failed_at = i
                break

        summary = {
            "runId": run_id,
            "pipelineId": pipeline_id,
            "version": record["version"],
            "projectId": record["project_id"],
            # Workspace-relative, because the absolute form is the host's
            # directory layout and this record is served to a client. The
            # frontend already scrubs it on arrival; not writing it down in the
            # first place fixes it for every other consumer too.
            "datasetPath": _workspace_relative(record["project_id"], dataset_path),
            # WHICH file each own-input node read. A run that read four files
            # and reports one is a run nobody can reproduce, and this is the
            # only record of the other three.
            "inputs": {
                node: _workspace_relative(record["project_id"], path)
                for node, path in read_by_node.items()
            },
            # Provenance, so "the same data" and "a file that changed underneath
            # us" are distinguishable after the fact. Two runs used to be
            # indistinguishable from two runs on different content.
            **_dataset_provenance(dataset_path),
            "status": "stopped" if stopped else "failed" if failed_at is not None else "complete",
            "failedAtStep": failed_at,
            "stepsRun": len(results),
            "stepsTotal": len(record["steps"]),
            "startedAt": started_at,
            "finishedAt": datetime.now(timezone.utc).isoformat(),
            "durationSec": round(time.perf_counter() - started, 3),
            "results": results,
            "persisted": True,
        }
        if output_spec is not None:
            # A run that was asked for a named answer and did not produce one
            # says so. It must NOT be reported as a value-bearing success: a
            # standing signal treats `ok: False` as a failed refresh and keeps
            # serving the last value that really computed.
            summary["outputValue"] = extracted or {
                "ok": False,
                "reason": (
                    f"step {output_spec.get('step')} did not run"
                    if failed_at is not None or len(results) <= int(output_spec.get("step", 0))
                    else f"step {output_spec.get('step')} produced no value"
                ),
            }
        summary["answerStatus"] = (
            "not_produced" if failed_at is not None or stopped else
            "not_declared" if output_spec is None else
            "produced" if summary["outputValue"].get("ok") else "not_produced"
        )
        summary["mode"] = cfg.mode
        # WHETHER THE ANSWER IS STILL THE ANSWER. The replay was already fast,
        # deterministic and model-free, and it reported three correct new
        # figures in last quarter's shape while the finding they supported had
        # inverted. This is the sentence that was missing; it costs no model
        # call, and it is computed before the run is filed so the stored record
        # carries it too.
        summary["conclusion"] = _conclusion(pipeline_id, summary)
        if unregistered:
            summary["modelsNotRegistered"] = unregistered
            summary["modelsNotRegisteredReason"] = (
                f"this pipeline runs in {cfg.mode} mode, so the trained model was written "
                "to the workspace but not registered as scoreable. Switch the mode to "
                "standing, or turn on register_models, if later runs should be able to "
                "score with it."
            )
        # The run, as a graph, beside the run as a record. Both, because they
        # answer different questions: the record says what this run did, the
        # graph says what it stands on and which version of each file it read.
        _run_graph.record_pipeline_run(run_id, project_id, summary)
        try:
            store.save_pipeline_run(run_id, pipeline_id, project_id, summary)
        except sqlite3.IntegrityError as e:
            # The project was deleted while this was running, so the run row's
            # foreign key no longer resolves. That used to escape as an
            # unhandled IntegrityError and become an HTTP 500, throwing away
            # twelve seconds of sandbox work and a trained artefact along with
            # the stack trace. The results are real either way; say plainly that
            # they were not filed.
            logger.warning("pipeline run %s could not be persisted: %s", run_id, e)
            summary["persisted"] = False
            summary["persistNote"] = (
                "This run finished, but its project was deleted while it was in flight, so the "
                "run could not be filed against it. The results below are what it measured."
            )
        return summary

    # ------------------------------------------------------------------
    @staticmethod
    def _refuse_stale(
        step: "PipelineStep",
        produced: set[str],
        writes: set[str],
        project_id: str,
        before: dict[str, Optional[tuple]],
    ) -> None:
        """Refuse rather than read a file this run did not produce.

        Two ways a step reads last month's data while reporting `complete`:

        1. it names a literal path that is neither the dataset nor any earlier
           step's output — the `from_agent_steps` guard, which never ran here,
           so every row saved before it landed replayed unchecked;
        2. it names a path an earlier step was SUPPOSED to write and did not.
           Whether a write executes cannot be read off the source (it may sit in
           a branch that is false on this data), so the file itself is asked: if
           its fingerprint is unchanged from before this run started, it was not
           regenerated and reading it is reading history.

        CEILING, stated as the mechanism and not narrower: the fingerprint is
        `(st_mtime_ns, st_size)`. It is NOT the bytes, so this refuses ANY
        rewrite whose size and mtime both happen to match — content irrelevant,
        byte-identity not required. Measured: a step that rewrote a 7,853-byte
        intermediate to 45 bytes and restored `st_mtime_ns` exactly was accepted
        (size differs), so the size half is load-bearing; a same-size
        regeneration inside one filesystem mtime tick (2 s on FAT32/SMB) reads
        as "not regenerated" and is a false refusal. The upgrade is to hash the
        file instead — deliberately not done, because it re-reads every declared
        intermediate on every step of every run.
        """
        bound_inputs = {
            input_token(binding.split(":", 1)[1])
            for binding in step.bindings if binding.startswith("INPUT:")
        }
        stale = _stale_data_paths(step.args, produced | writes, bound_inputs)
        if stale:
            raise PipelineError(
                f"step '{step.label or step.capability}' reads {stale[0]!r}, which is neither "
                "this run's dataset nor a file an earlier step of this pipeline writes. The "
                "sandbox's working directory is the same workspace every run, so that name "
                "still resolves — to the OLD file — and the run would report success on stale "
                "data. Refusing instead."
            )
        for path in sorted(_mentioned_paths(step.args) - writes):
            if path in produced and _fingerprint(project_id, path) == before.get(path):
                raise PipelineError(
                    f"step '{step.label or step.capability}' reads {path!r}, which an earlier "
                    "step of this pipeline was supposed to write and did not — the file on disk "
                    "is unchanged from before this run began. It is left over from a previous "
                    "run, so reading it would report last run's answer as this run's."
                )

    # ------------------------------------------------------------------
    # EXPORT BOUNDARY
    # ------------------------------------------------------------------
    @classmethod
    def export_manifest(cls, project_id: str) -> dict[str, Any]:
        """State plainly what leaves Labrynn and what does not.

        Written as data rather than prose so the UI cannot drift from the policy,
        and so a user can see the boundary instead of discovering it by hitting
        a wall.
        """
        return {
            "projectId": project_id,
            "exportable": {
                "source_data": "Every file you uploaded, unchanged.",
                "built_datasets": "Datasets produced by the Data Foundry, as CSV.",
                "results": "Findings, statistics and test outputs, as JSON.",
                "figures": "Plots produced during analysis, as PNG.",
                "reports": "Lineage and synthesis documents, as Markdown.",
                "generated_code": (
                    "Analysis snippets an agent wrote during exploration. These reproduce "
                    "individual computations; they are not the pipeline."
                ),
            },
            "not_exportable": {
                "pipeline_definition": (
                    "A pipeline is a configuration of the Labrynn runtime, not a document. "
                    "Its steps dispatch through the sandbox, the evidence ledger, the "
                    "anti-hallucination gate and multiplicity control. Exported as a file it "
                    "would either omit those guarantees — producing numbers with none of the "
                    "checks that made them trustworthy — or simply not run. Pipelines execute "
                    "in Labrynn; their inputs and outputs are yours to take."
                ),
            },
            "note": (
                "Your data is never held hostage. Everything you brought and everything a "
                "pipeline produces can be exported at any time."
            ),
        }

    @classmethod
    def export_pipeline(cls, pipeline_id: str) -> None:
        """Always raises. Present so the refusal is explicit and testable."""
        raise PipelineNotExportable(
            f"Pipeline {pipeline_id} cannot be exported as a standalone script. "
            "It runs inside Labrynn, which supplies its sandbox, verification and "
            "lineage. Export its inputs and results instead: "
            "GET /api/projects/{projectId}/export-manifest lists exactly what is available."
        )


#: Agent tool -> (capability, the argument rename it needs). DERIVED from each
#: capability's own `Replay.tool` / `Replay.arg_map`, so a tool cannot be
#: promotable in one module and unknown in the other.
#:
#: A tool ABSENT here has no capability at all, which is the reachability gap
#: this whole audit exists to measure: a pipeline promoted from a run that used
#: one does not contain the step that produced the finding. That absence is
#: reported by `tests/test_engine_discovery.py` with a count, not annotated
#: here as though it were a design choice.
_TOOL_TO_CAPABILITY: dict[str, tuple[str, dict[str, str]]] = _registry().tool_bindings()

#: Capabilities whose work must happen inside the pipeline's own project, not
#: the shared workspace root. The id is supplied by the runtime at replay time.
#:
#: DERIVED from the input schema, which is the only party that can be right
#: about it — both failure modes are the schema's verdict. Passing `project_id`
#: to a capability that does not declare it is rejected by `invoke` as an
#: unknown argument; withholding it from one that declares it REQUIRED fails
#: the same call from the other side. `web_search` and `web_read_page` stay out
#: for exactly the reason they always did, and now they stay out because they
#: do not declare the argument rather than because somebody remembered.
#:
#: The hand-kept version of this set omitted `knowledge_context`, whose schema
#: declares `project_id` required. Deriving it closes that as a side effect.
_NEEDS_PROJECT: frozenset[str] = _registry().needs_project()

#: Capabilities whose relative OUTPUT path resolves against the workspace root.
#: The replay half of the live loop's `output_root=project_root(pid)`; see
#: `RUNTIME_ARGS` for what its absence cost. Kept separate from `_NEEDS_PROJECT`
#: because these take a DIRECTORY, not an id, and derived the same way: from the
#: schema that declares the argument.
_NEEDS_OUTPUT_ROOT: frozenset[str] = _registry().needs_output_root()

def _resolve_dataset_args(args: dict[str, Any], project_id: str) -> dict[str, Any]:
    """Absolute-ise the path arguments a precondition will `exists()`-check.

    ONLY the dataset-path arguments, read from `capabilities._DATASET_ARG_NAMES`
    -- the same tuple the probe itself consults -- so this cannot come to
    resolve a key the check does not look at, or miss one it does.

    A path already absolute is left alone, and one that escapes the project is
    left alone too: `resolve_in_project` refuses it, and a pipeline is not the
    place to discover that. The capability's own containment check is what
    should refuse it, with its own sentence.
    """
    from app.engines import workspace_tools as wt
    from app.engines.capabilities import _DATASET_ARG_NAMES

    out = dict(args)
    for name in _DATASET_ARG_NAMES:
        value = out.get(name)
        if not isinstance(value, str) or not value:
            continue
        if pathlib.Path(value).is_absolute():
            continue
        try:
            out[name] = str(wt.resolve_in_project(project_id, value))
        except Exception:  # pragma: no cover - escaping path, left to the capability
            continue
    return out


#: Output keys a capability uses to name a file it WROTE. `path` was the whole
#: convention and the comment in `run` says so -- "the one key a capability uses
#: to name a file it produced" -- which is expressible only by a capability that
#: writes exactly one file. `document_read` writes two (the extracted text, and
#: the CSV of any unambiguous table), so it cannot say so through one key.
#:
#: WHY THIS MATTERS AT RUN TIME. The run already read `path` out of each output,
#: for dataflow, and threw the fact away as far as `produced` was concerned --
#: so the very next step was refused for reading a file the previous step had
#: demonstrably just written. Measured: paper 5's pipeline re-fetched its paper
#: and re-read it, both green, and then died on step 3 reading the text file
#: step 2 had produced seconds earlier. The pipeline saved; it could not run.
#:
#: A SET, not a scan of every string in the output. Treating any path-shaped
#: value as "written" would let a capability that merely NAMES its input file
#: license a stale read of it, which is the hole this whole check exists to
#: close.
_OUTPUT_PATH_KEYS = ("path", "textPath", "datasetPath")


def _paths_written_by(output: Any, project_id: str) -> set[str]:
    """Workspace-relative paths this step's output says it wrote.

    Normalised the same way `_write_targets` normalises declared writes, so the
    two sources of truth about "what exists now" are comparable. An absolute
    path outside the project is dropped rather than trusted: it cannot be what a
    later step reads by relative name.
    """
    if not isinstance(output, dict):
        return set()
    from app.engines import workspace_tools as wt

    out: set[str] = set()
    for key in _OUTPUT_PATH_KEYS:
        value = output.get(key)
        if not value or not isinstance(value, str):
            continue
        try:
            rel = wt.relative_in_project(project_id, value)
        except Exception:  # pragma: no cover - unusable path
            continue
        normalised = _norm_path(rel)
        if normalised and not pathlib.Path(normalised).is_absolute():
            out.add(normalised)
    for value in output.get("artifacts") or []:
        if not isinstance(value, str):
            continue
        try:
            rel = wt.relative_in_project(project_id, value)
        except Exception:
            continue
        normalised = _norm_path(rel)
        if normalised and not pathlib.Path(normalised).is_absolute():
            out.add(normalised)
    return out


#: Capabilities that record WHICH run produced their result. Deliberately the
#: same shape as `_NEEDS_PROJECT` rather than a clever derivation from the
#: schema: `model_train` also declares `run_id`, and filling it there would
#: silently re-prefix every replay's model ids, which is a behaviour change
#: nobody asked for. A published signal value with no run recorded is the only
#: link back to the run that computed it, and it was missing.
_NEEDS_RUN_ID = frozenset({"signal_publish"})


def _upstream_file(
    step: "PipelineStep", produced: dict[str, str], project_id: str
) -> Optional[str]:
    """The file this step's upstream node WROTE, resolved in the project.

    `produced` is keyed by node id and holds what each finished step reported
    as `path` — the shape a capability uses to say "here is the file I wrote".
    Only `external_api_fetch` reports one today; a capability that starts
    writing files must report it the same way or its downstream nodes go on
    reading the run's seed dataset.

    Ambiguity is a refusal, not a pick: a node fed by two nodes that each wrote
    a file has no single input, and choosing one of them silently is how a
    pipeline comes to measure the wrong file and report `complete`.
    """
    from app.engines import workspace_tools as wt

    upstream = sorted(n for n in step.needs if produced.get(n))
    if not upstream:
        return None
    if len(upstream) > 1:
        raise PipelineError(
            f"step '{step.label or step.capability}' is fed by {upstream}, and each of "
            "them wrote a file, so which one this step reads is undecided. Connect it to "
            "one of them, or give the node its own input and choose the file per run."
        )
    try:
        return str(wt.resolve_in_project(project_id, produced[upstream[0]]))
    except (ValueError, OSError, wt.WorkspacePathError) as e:
        raise PipelineError(
            f"step '{step.label or step.capability}' reads what {upstream[0]!r} wrote, and "
            f"that path does not resolve inside this workspace: {e}"
        ) from None


def _fingerprint(project_id: str, relative_path: str) -> Optional[tuple]:
    """`(st_mtime_ns, st_size)` of a workspace file, or None if it is not there.

    What separates "an intermediate this run rebuilt" from "a file with the
    right name left behind by the last one" — cheaply, and therefore not by
    content. See the ceiling on :meth:`PipelineEngine._refuse_stale`: two
    different files with the same size and mtime are indistinguishable here.
    """
    from app.engines import workspace_tools as wt

    try:
        stat = wt.resolve_in_project(project_id, relative_path).stat()
    except (OSError, ValueError, wt.WorkspacePathError):
        return None
    return (stat.st_mtime_ns, stat.st_size)


def _workspace_relative(project_id: str, path: Optional[str]) -> Optional[str]:
    """`data/new.csv` rather than `C:\\Users\\...\\workspace\\proj\\data\\new.csv`."""
    if not path:
        return path
    from app.engines import workspace_tools as wt

    try:
        return str(Path(path).resolve().relative_to(wt.project_root(project_id))).replace(
            "\\", "/")
    except (ValueError, OSError, wt.WorkspacePathError):
        return path


def _register_models(
    run_id: str, project_id: str, pipeline_id: str, output: Any
) -> None:
    """File a replay's trained models so `/saved-models` can find them.

    Every replay of a training pipeline wrote a fresh champion joblib into
    `<project>/models/` and wrote NO row: `select count(*) from models` was
    unchanged, `GET /api/saved-models/{id}` 404'd, and the artefact could not be
    scored. `models.run_id` is a foreign key, so the replay gets its own run row
    — which is honest, it is a run — closed immediately so boot reconciliation
    never adopts it.
    """
    rows = (output or {}).get("models") if isinstance(output, dict) else None
    if not rows:
        return
    try:
        store.create_run(run_id, project_id, f"pipeline replay {pipeline_id}")
        store.save_models(run_id, project_id, rows)
        store.finish_run(run_id, "complete")
    except Exception:  # pragma: no cover - bookkeeping must not kill a run
        logger.warning("could not register replay models for %s", project_id, exc_info=True)


def _failure_reason(stderr: Any) -> str:
    """The exception line, without the traceback frames or the script's path.

    `str(stderr)[-400:]` — the old body — is the TAIL of a Python traceback,
    which is lines of the generated script plus the sandbox's temp-file path on
    the host. This router states it returns no generated code and
    `GET /pipelines/{id}/runs` served exactly that, rendered on the pipelines
    page. The last non-frame line is the part that tells the user anything.
    """
    lines = [ln for ln in str(stderr).strip().splitlines() if ln.strip()]
    body = [ln for ln in lines
            if not ln.startswith((" ", "\t", "Traceback (most recent call last)"))]
    return (body[-1] if body else "the step failed without a message")[:400]


def _dataset_provenance(dataset_path: Optional[str]) -> dict[str, Any]:
    """Content hash and row count of the file a run actually read."""
    if not dataset_path:
        return {"datasetSha256": None, "datasetRowCount": None}
    path = Path(dataset_path)
    if not path.exists():
        return {"datasetSha256": None, "datasetRowCount": None}
    try:
        from app.engines.data_engine import DataEngine, sha256_file

        return {
            "datasetSha256": sha256_file(path),
            "datasetRowCount": DataEngine.profile_file(path).rowCount,
        }
    except Exception:
        # Provenance is a record, not a gate: a hash we could not compute is
        # reported as absent, never as a plausible-looking value.
        return {"datasetSha256": None, "datasetRowCount": None}


def _result_keys(output: Any) -> list[dict[str, str]]:
    from app.engines.investigation import InvestigationEngine

    if not isinstance(output, dict):
        return []
    parsed = InvestigationEngine.parse_result_block(str(output.get("stdout") or ""))
    block = parsed if isinstance(parsed, dict) else output
    keys: list[dict[str, str]] = []
    for key, value in block.items():
        if not isinstance(key, str) or not key or len(key) > 80:
            continue
        if key in {"stdout", "stderr", "status", "success", "error", "path"}:
            continue
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)) and math.isfinite(value):
            keys.append({"key": key, "kind": "number"})
        elif isinstance(value, str) and value:
            keys.append({"key": key, "kind": "text"})
        if len(keys) == 32:
            break
    return keys


def _result_values(output: Any) -> dict[str, float | str]:
    from app.engines.investigation import InvestigationEngine

    if not isinstance(output, dict):
        return {}
    parsed = InvestigationEngine.parse_result_block(str(output.get("stdout") or ""))
    block = parsed if isinstance(parsed, dict) else output
    values: dict[str, float | str] = {}
    for key, value in block.items():
        if not isinstance(key, str) or not key or len(key) > 80:
            continue
        if key in {"stdout", "stderr", "status", "success", "error", "path"}:
            continue
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)) and math.isfinite(value):
            values[key] = value
        elif isinstance(value, str) and value and len(value) <= 240:
            values[key] = value
        if len(values) == 32:
            break
    return values


def _extract_output(output: Any, spec: dict[str, Any]) -> dict[str, Any]:
    """Pull a pipeline's declared ANSWER out of one step's raw output.

    Deliberately a dict lookup and nothing more. The step already prints a
    `<<<LABRYNN_RESULT>>>{json}<<<END>>>` block — the codebase's existing
    named-output convention — so the extractor reads a key out of it. No
    expression language, no LLM pass: a value whose derivation cannot be stated
    in one sentence has no business being published over an API.

    Returns `{"ok": False, "reason": ...}` rather than a plausible number when
    the key is not there. An absent measurement is not a weak one.
    """
    from app.engines.investigation import InvestigationEngine

    key = spec["key"]
    block: Any = None
    if isinstance(output, dict) and key in output:
        block = output
    elif isinstance(output, dict):
        parsed = InvestigationEngine.parse_result_block(str(output.get("stdout") or ""))
        if isinstance(parsed, dict):
            block = parsed
    if not isinstance(block, dict) or key not in block:
        return {"ok": False, "reason": (
            f"step {spec['step']} produced no key {key!r}. A standing signal reads its value out "
            "of the step's result block by name; nothing else is guessed."
        )}

    value = block[key]
    if spec.get("kind", "number") == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return {"ok": False, "reason": (
                f"step {spec['step']} key {key!r} is {type(value).__name__}, not a number, and the "
                "signal is declared numeric"
            )}
        value = float(value)
        # NaN and inf are floats, so the TYPE check passes them. Downstream
        # they became `state: current, usable: true, value: null` — a signal
        # published as good with no value in it. "I could not tell" is not a
        # measurement; say so here, where every consumer of the extracted
        # answer sees it, not only the one that was patched.
        if not math.isfinite(value):
            # `notFinite` is the machine-readable half: "the run crashed" and
            # "the run ran and its answer was NaN" are acted on differently, so
            # a consumer that wants that distinction (signals calls it
            # `not_a_number`) reads the flag rather than the sentence.
            return {"ok": False, "notFinite": True, "raw": repr(block[key]), "reason": (
                f"step {spec['step']} key {key!r} is {block[key]!r}, which is not a finite "
                "number (a division by zero, an empty correlation, or an overflow). The step "
                "ran; it did not measure anything."
            )}
    else:
        value = str(value)

    out: dict[str, Any] = {"ok": True, "value": value}
    for field_name, spec_key in (("ci", "ci_key"), ("values", "values_key"),
                                 ("evidence_count", "evidence_count_key")):
        name = spec.get(spec_key)
        if name and name in block:
            candidate = block[name]
            # A per-source list feeds the `agreement` confidence basis and is
            # stored in the value row; cap it so a 100k-row output cannot become
            # a 100k-element JSON blob in the database.
            if field_name == "values" and isinstance(candidate, list) and len(candidate) > 500:
                candidate = candidate[:500]
            out[field_name] = candidate
    return out


def _findings(output: Any) -> dict[str, Any]:
    """`replay.findings`, and it NEVER raises.

    A conclusion diff is commentary on a run, never a gate on one. An analysis
    that finished must not be lost to a crash in the code that describes it --
    this file has already paid for that once, where the call recording a
    failure raised `UnboundLocalError` over the failure it was recording.
    """
    try:
        return _replay.findings(output)
    except Exception:  # pragma: no cover - defensive
        logger.warning("findings could not be derived for a step output", exc_info=True)
        return {}


def _conclusion(pipeline_id: str, summary: dict[str, Any]) -> dict[str, Any]:
    """Compare this run with the last run OF THE SAME VERSION. No LLM.

    SAME VERSION is the load-bearing word. Two versions are two procedures, and
    diffing their outputs would report an edit to the pipeline as a change in
    the data -- the one confusion this whole object exists to prevent, made by
    the object itself.

    A first run has nothing to compare against and says so. `unknown` here is
    not a degraded `unchanged`: "I have no earlier run" and "the finding held"
    are different facts and collapsing them is how a replay comes to look
    reassuring by default.
    """
    # ponytail: reads up to 20 whole run payloads to find the one comparable
    # baseline, because `pipeline_runs` is the projection that exists. Upgrade
    # path if this shows up in a profile: a query returning `runId`, `version`
    # and `results[*].findings` only. Runs saved before this feature carry no
    # findings and are skipped, so an old pipeline reads all 20 and compares
    # nothing until its second run under this code -- correct, and the one
    # case where the read is wasted.
    try:
        previous = [
            r for r in store.pipeline_runs(pipeline_id, limit=20)
            if r.get("runId") != summary.get("runId")
            and r.get("version") == summary.get("version")
            and any((s or {}).get("findings") for s in (r.get("results") or []))
        ]
    except Exception:  # pragma: no cover - defensive
        logger.warning("previous runs could not be read for a conclusion diff", exc_info=True)
        return {"verdict": "unknown", "note": "The earlier runs of this pipeline could not "
                                              "be read, so no comparison was made."}
    if not previous:
        return {"verdict": "unknown", "stages": [], "inverted": [], "moved": [], "unknown": [],
                "note": ("First run of this version of the pipeline, so there is nothing to "
                         "compare it with. The next run will say whether the conclusion held.")}
    try:
        return _replay.conclusion_diff(previous[0], summary)
    except Exception:  # pragma: no cover - defensive
        logger.warning("conclusion diff failed", exc_info=True)
        return {"verdict": "unknown",
                "note": "The comparison with the previous run could not be computed."}


#: Kept whole when a record is too big to store whole: any top-level value that
#: is a single reading rather than a table. A `p_value` is 20 characters and a
#: `checks` array is two thousand, and clipping the record at a character count
#: dropped both.
_SCALAR = (str, int, float, bool, type(None))


def _summarise(output: Any, limit: int = 2000) -> Any:
    """Keep a run record readable without discarding what it measured.

    THE SCALARS SURVIVE THE CLIP. This truncated at a character count and
    returned `{"truncated", "preview"}` and nothing else, so a step whose output
    grew past the limit stored a record from which **the headline number could
    not be read at all** -- `results[0]["output"]["p_value"]` raised `KeyError`
    on exactly the runs whose output was big enough to matter. The caller's own
    comment beside `findings` says this in as many words about conclusions; it
    is just as true of the measurement.

    So an over-long dict keeps every top-level SINGLE READING -- status, n,
    p_value, the column names -- and the bulky members live on in `preview` as
    before. `truncated` and `preview` are still there and still mean what they
    meant, because `api/signals.py` and the replay tests branch on them.

    A list has no keys to keep, so it is previewed whole as before.
    """
    if isinstance(output, (dict, list)):
        text = json.dumps(output, default=str)
        # Was `json.loads(text[:0] or "null") or {...}` — text[:0] is always ""
        # so the expression always took the dict anyway. Same behaviour, minus
        # the three-step no-op that reads as a bug.
        if len(text) <= limit:
            return output
        clipped: dict[str, Any] = {"truncated": True, "preview": text[:limit]}
        if isinstance(output, dict):
            kept = {
                k: v for k, v in output.items()
                # `truncated`/`preview` are this function's own words and a
                # value of the same name from the step would shadow them.
                if k not in clipped
                and isinstance(v, _SCALAR)
                # A long free-text field is not a reading; it is the bulk this
                # clip exists to remove, and it is still in the preview.
                and len(str(v)) <= 200
            }
            clipped.update(kept)
        return clipped
    text = str(output)
    return text if len(text) <= limit else text[:limit] + " …[truncated]"
