"""A run, stored as a graph instead of a transcript plus a list of steps.

WHY THIS EXISTS. Persistence on the `AgentLoop` path was not shallow, it was
absent: eleven field runs left zero rows in `runs`, `steps`, `findings`,
`hypotheses` and `mem`. The reason measured at `b11a806` is not that callers
forgot -- `runs.project_id` is a foreign key and only `app/api` ever created the
project row, so `store.create_run` raised `FOREIGN KEY constraint failed` for
every script that drove the loop directly. The durable record was whatever the
caller happened to build, and most callers could not build one at all.

So the writer moved. The loop owns its own record now, through three calls, and
this module is what they call.

WHAT WAS EXTENDED RATHER THAN INVENTED, because a ground-up design would have
discarded three contracts that already work:

    graph.Graph          nodes with kinds, edges that must name their basis,
                         merge on re-observation, and `reaches` / `paths` /
                         `neighbours`. No traversal code was written here.
    knowledge_graph      the node and edge VOCABULARY. `dataset`, `hypothesis`,
                         `test`, `claim`, `supports`, `refutes` are imported,
                         not redefined, so the two graphs remain one vocabulary
                         and a future merge is a union rather than a mapping.
    PipelineEngine.run   the per-run record that already worked: content hash
                         of the input, per-step result, duration, status. Every
                         field of it is a node or an attribute here, and the
                         pipeline path writes into the SAME graph as the agent
                         path through `record_pipeline_step`.

WHAT IS NEW, and it is only two things: the storage is rows rather than a
workspace JSON file, because "where did this claim come from" has to be a
traversal and not a full-project load; and a file is identified by its CONTENT,
not its path.

THE FILE-IDENTITY RULE, which is the one genuinely new idea here. Three runs of
one pipeline produced three durable run records and ONE artifact file, silently
overwritten twice. Runs were versioned; their outputs were not. A `file` node's
id therefore carries the first twelve hex of its sha256, so writing a path a
second time creates a SECOND node and a `supersedes` edge between them. Nothing
in the record ever changes meaning after the fact, which is the only property
that makes a stored lineage worth reading.

TWO FIELDS THE PER-STEP CONTRACT WAS MISSING, both of which the process already
had in hand and dropped:

    cost    `context_usage` sums per-call usage and keeps only the total, so
            no step could be costed. Taken here as the DELTA of the run's
            token ledger across the step.
    model   `llm_factory` logs the resolved provider/model to stdout at line
            672 and stores it nowhere, so no run could be attributed to a
            model and no two models could be compared. Read off the resolver
            at each step.

Neither is inferred. An unmeasured cost is recorded as `None`, never as zero:
"it was free" and "nobody counted" are different facts.

WHAT THIS MODULE DOES NOT WRITE. `evidence` nodes and the `supports` /
`refutes` edges that bind a claim to what stands behind it. That is the Evidence
Graph and BUILDER-2 owns it; the kinds are declared below and left empty so his
edges land inside this graph rather than beside it.

NOTHING HERE CAN FAIL A RUN. Every entry point is wrapped, logs on failure and
returns. The shape being corrected is `agent_loop.py:9005`, where the only call
to `create_run` in the whole loop sits inside an exception handler for
something else.
"""
from __future__ import annotations

import logging
import re
import os
import shutil
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from app import store
from app.engines.graph import Edge, Graph, Node
# THE VOCABULARY IS IMPORTED, NOT RETYPED. Six of the twelve node kinds and two
# of the seven edge kinds already exist on the knowledge graph and mean exactly
# the same thing there. Two copies of a kind string is two graphs that cannot be
# unioned, and the drift would be invisible until somebody tried.
#
# `CLAIM` IS IMPORTED AND NEVER WRITTEN HERE. It is declared so BUILDER-2's
# claim nodes -- answer sentences carrying `(kind, text, span)`, bound to
# evidence by `EvidenceLedger.ref_for` -- are in this graph's vocabulary. This
# builder minting a `claim` for anything else is a collision, and
# `test_a_failed_step_is_on_the_record_with_what_blocked_it` asserts it does
# not happen.
from app.engines.knowledge_graph import (
    CLAIM,
    DATASET,
    HYPOTHESIS,
    REFUTES,
    SUPPORTS,
    TEST,
)

logger = logging.getLogger(__name__)

GRAPH_KIND = "run"

#: The version of the OUTPUT node's attribute set. Bumped when an attribute is
#: ADDED to it, and read instead of the attribute when a reader needs to know
#: whether it could have been written.
#:
#: IT IS `artifact: 2`'s ARGUMENT, one layer down, and it is here because the
#: same confusion has now cost this project two findings. An output node written
#: before this constant has no `objective` key at all; one written after has
#: `objective: null` when the run genuinely filed no check. Those are different
#: facts -- "no writer existed" and "the run took no check" -- and
#: `attrs.get("objective")` returns None for both, which is exactly how
#: `routeLog: None` was reported as a fact about a run when it was a fact about
#: its writer. A reader that needs the distinction checks THIS.
#:
#: 1 is every node in the store today, retroactively, by the absence of the key.
OUTPUT_RECORD_VERSION = 2

# -- node kinds -------------------------------------------------------------
# The six above, plus the six a RUN has that a knowledge graph does not.
REQUEST = "request"      # the objective, as the user wrote it
PLAN = "plan"            # the pre-registration the run executed against
LLM_CALL = "llm_call"    # one turn of the model: its cost and its name
TOOL_CALL = "tool_call"  # one executed step
FILE = "file"            # one file at one CONTENT HASH, never one path
TRANSFORM = "transform"  # a tool_call that both read a file and wrote one
EVIDENCE = "evidence"    # RESERVED. BUILDER-2 writes these; see the header.
OUTPUT = "output"        # the answer the run returned

#: Everything a node may be. Declared so a typo becomes a refusal instead of a
#: node kind nothing queries and nobody notices is empty.
NODE_KINDS = frozenset({
    REQUEST, PLAN, LLM_CALL, TOOL_CALL, FILE, DATASET, TRANSFORM,
    HYPOTHESIS, TEST, EVIDENCE, CLAIM, OUTPUT,
})

# -- edge kinds -------------------------------------------------------------
PRODUCED_BY = "produced_by"    # thing -> what made it
USED_BY = "used_by"            # input -> the step that read it
DERIVED_FROM = "derived_from"  # output file -> the input file behind it
BLOCKED_BY = "blocked_by"      # a step or an answer -> what stopped it
SUPERSEDES = "supersedes"      # this version of a path -> the previous one
# SUPPORTS / REFUTES are imported. Nothing in this module writes them.

EDGE_KINDS = frozenset({
    PRODUCED_BY, USED_BY, DERIVED_FROM, SUPPORTS, REFUTES, BLOCKED_BY, SUPERSEDES,
})

#: Tools whose step is more than a tool call, and what it is instead.
#:
#: DATA, not branches, and the list is short on purpose. A tool absent from here
#: is an ordinary `tool_call`, which is honest; guessing a semantic kind from a
#: name is how a graph acquires an arrow nobody measured. `transform` is NOT in
#: here because it is decided structurally -- a step that read a file and wrote
#: one IS a transform whatever it is called, and a step named for transforming
#: that wrote nothing is not.
_KIND_BY_TOOL: dict[str, str] = {
    "record_hypothesis": HYPOTHESIS,
    "test_hypothesis": TEST,
    "test_precedence": TEST,
    "model_score": TEST,
}

#: Argument names that name an INPUT file. Same shape and same reason as
#: `pipeline_engine._OUTPUT_PATH_KEYS`: the coupling between a tool's arguments
#: and the lineage graph is one readable table rather than a branch per tool.
_INPUT_PATH_ARGS = (
    "file_path", "dataset_path", "path", "source_path", "input_path", "csv_path",
)


# ---------------------------------------------------------------------------
# THE ARTIFACT REGISTRY — what a file node carries beyond its identity
#
# The addressing was solved yesterday: a file node is `file:<path>@<sha[:12]>`,
# and two runs writing one path leave two nodes and a `supersedes` edge. So the
# run graph could already SEE the overwrite. It could not say what kind of
# thing was overwritten, whether the bytes now on disk are still the recorded
# bytes, or where the bytes that were replaced went -- they went nowhere, they
# were destroyed. Three facts, added here, over the same two tables.
# ---------------------------------------------------------------------------
RAW_DATA = "raw_data"
CLEANED_DATA = "cleaned_data"
MODEL = "model"
FIGURE = "figure"
REPORT = "report"
CODE = "code"
PAPER = "paper"
CITATION = "citation"
UNKNOWN = "unknown"

ARTIFACT_TYPES = frozenset({
    RAW_DATA, CLEANED_DATA, MODEL, FIGURE, REPORT, CODE, PAPER, CITATION, UNKNOWN,
})

#: How confident the type is, and this is the whole honesty of the feature.
#:
#: `structural` -- read off the GRAPH. A fact: this file has recorded inputs
#:                 behind it, or it is the file the run was handed.
#: `extension`  -- read off the NAME. A guess, and a decent one, but a `.png`
#:                 holding a scanned receipt is a figure to this table.
#: `assumed`    -- a guess about the world OUTSIDE the registry: nothing we
#:                 watched produced this, so we are calling it a source. It may
#:                 have been derived by something we never saw.
#: `none`       -- no basis at all; the type is `unknown` and says so.
TYPE_BASES = frozenset({"structural", "extension", "assumed", "none"})

#: Extension -> type. A TABLE, not branches, for the same reason `_KIND_BY_TOOL`
#: is one: a branch per extension is where a classifier grows a special case.
#:
#: `.pdf` IS DELIBERATELY ABSENT. It is the one extension that maps to three of
#: the user's eight types -- a paper, a report, a figure exported to print --
#: and the name cannot separate them. It is resolved structurally below, which
#: is the only honest split available.
_TYPE_BY_EXT: dict[str, str] = {
    ".csv": "@data", ".tsv": "@data", ".psv": "@data", ".parquet": "@data",
    ".feather": "@data", ".xlsx": "@data", ".xls": "@data", ".json": "@data",
    ".jsonl": "@data", ".ndjson": "@data", ".dta": "@data", ".sav": "@data",
    ".arrow": "@data", ".orc": "@data", ".avro": "@data", ".db": "@data",
    ".sqlite": "@data",

    ".png": FIGURE, ".jpg": FIGURE, ".jpeg": FIGURE, ".svg": FIGURE,
    ".gif": FIGURE, ".webp": FIGURE, ".tif": FIGURE, ".tiff": FIGURE,
    ".eps": FIGURE, ".bmp": FIGURE,

    ".py": CODE, ".r": CODE, ".rmd": CODE, ".sql": CODE, ".sh": CODE,
    ".ipynb": CODE, ".js": CODE, ".ts": CODE, ".jl": CODE, ".do": CODE,
    ".m": CODE, ".scala": CODE, ".rs": CODE, ".go": CODE,

    ".md": REPORT, ".txt": REPORT, ".rst": REPORT, ".html": REPORT,
    ".htm": REPORT, ".docx": REPORT, ".odt": REPORT, ".tex": REPORT,

    ".pkl": MODEL, ".pickle": MODEL, ".joblib": MODEL, ".onnx": MODEL,
    ".pt": MODEL, ".pth": MODEL, ".h5": MODEL, ".hdf5": MODEL,
    ".keras": MODEL, ".safetensors": MODEL, ".pmml": MODEL, ".cbm": MODEL,
    ".ubj": MODEL,

    ".bib": CITATION, ".ris": CITATION, ".nbib": CITATION, ".enw": CITATION,
}

#: Above this, the bytes are NOT copied into the content store and the node
#: says so. A registry that copies every checkpoint a training loop writes is a
#: disk bomb with a provenance feature attached; one that silently skips the
#: big ones is a liar. So: a cap, on the record, overridable.
_MAX_PRESERVE_BYTES_DEFAULT = 16 * 1024 * 1024


def _max_preserve_bytes() -> int:
    try:
        return int(os.environ.get("LABRYNN_ARTIFACT_MAX_BYTES")
                   or _MAX_PRESERVE_BYTES_DEFAULT)
    except ValueError:
        return _MAX_PRESERVE_BYTES_DEFAULT


def _content_store() -> Optional[Path]:
    """Where preserved bytes live: BESIDE the workspace, never inside it.

    `config.state_root()` exists because the database was moved out of the
    workspace "to put it beyond a sandboxed script's relative reach". The same
    argument decides this, harder: the whole point of preserving an artifact is
    that the process which is about to overwrite it must not be able to reach
    the copy. A content store inside the workspace is one `rm -rf derived/`
    away from being exactly as lost as the thing it was protecting.
    """
    try:
        from app.config import state_root

        return state_root() / "artifacts"
    except Exception:  # pragma: no cover - defensive
        return None


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _safe(fn):
    """Wrap an entry point so a persistence failure costs only the record."""
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception:  # pragma: no cover - defensive by design
            logger.warning("run graph: %s not recorded", fn.__name__, exc_info=True)
            return None
    wrapper.__name__ = fn.__name__
    wrapper.__doc__ = fn.__doc__
    return wrapper


def _fragment(project_id: str) -> Graph:
    return Graph(GRAPH_KIND, project_id)


def _resolve(project_id: str, path: str) -> Optional[Path]:
    """A workspace-relative path as something that can be hashed."""
    if not path:
        return None
    p = Path(path)
    if p.is_absolute():
        return p if p.exists() else None
    try:
        from app.engines import workspace_tools as wt

        root = wt.project_root_if_exists(project_id)
    except Exception:
        return None
    if root is None:
        return None
    full = root / p
    return full if full.exists() else None


def _digest(full: Path) -> Optional[str]:
    """sha256 of a file, or None. ALWAYS RE-READ, NEVER CACHED.

    A `(path, mtime, size)` cache was written here and deleted again, and the
    reason is worth keeping. Two writes of the same length within one
    filesystem timestamp tick collide on that key, so the second version would
    be served the first version's digest -- one `file` node instead of two, no
    `supersedes` edge, and a run's output silently attributed to content it
    never had. That is precisely the defect this module exists to close,
    reintroduced as an optimisation.

    And it buys nothing measurable. `sha256_file` streams; the loop's own
    measured cost is 27 seconds a step of model round-trip, against which
    re-hashing an input is noise.
    """
    try:
        from app.engines.data_engine import sha256_file

        return sha256_file(full)
    except Exception:
        logger.debug("run graph: could not hash %s", full, exc_info=True)
        return None


def classify(rel_path: str, *, derived: bool = False,
             given: bool = False) -> tuple[str, str]:
    """`(type, basis)` for a path. The basis says whether it is a fact.

    IS THE TYPE A GUESS OR A FACT? Both, and the node records which.

    ONE type is a FACT, and it is the one that matters: the raw/cleaned split.
    A data file this registry watched a step WRITE is cleaned; a data file the
    run was HANDED is raw. That is read off the graph, not off the name, and it
    is the distinction a reviewer actually needs -- "is this the thing I gave it
    or the thing it made".

    `derived` USED TO MEAN "written from inputs this registry also recorded",
    and that reading put four files the harness had just written into the
    reviewer's raw-input bucket: `run_python` passes code, not paths, so
    nothing resolved and `derived` came out False on a node the caller then
    gave a `produced_by` edge. WRITING IT IS THE OBSERVATION. Seeing what went
    in is a second, finer one, and it is the one `TRANSFORM` keeps.

    EVERY OTHER type is a guess from the extension, and is labelled one. A
    `.png` is a figure unless it is a scanned page. A `.pkl` is a model unless
    it is a cached dict. The table is right often enough to be useful and
    wrong often enough that a consumer must be able to tell, which is exactly
    what `typeBasis` is for.

    THE THIRD basis exists because the registry has edges. A data file with no
    recorded producer is called raw on the ASSUMPTION that nothing derived it
    -- but the registry only sees what ran under it, so a file some other tool
    computed last week looks identical to a hand-collected one. `assumed`, not
    `structural`, and the difference is not cosmetic: a consumer filtering for
    provenance-backed raw data must be able to drop this row.
    """
    ext = Path(rel_path).suffix.lower()
    if ext == ".pdf":
        # A PDF the run PRODUCED is its write-up; one it was HANDED is source
        # literature. The only split the evidence supports -- and it is
        # structural, so a consumer can see it was not guessed from ".pdf".
        return (REPORT, "structural") if derived else (PAPER, "structural")
    base = _TYPE_BY_EXT.get(ext)
    if base is None:
        # NOT a default. An unmapped extension is unknown, and the registry
        # says unknown. `.log`, `.yaml`, `.zip`, a file with no suffix at all
        # -- naming one of them `report` would put a guess into a field a
        # consumer is meant to be able to trust.
        return UNKNOWN, "none"
    if base != "@data":
        return base, "extension"
    if derived:
        return CLEANED_DATA, "structural"
    if given:
        return RAW_DATA, "structural"
    return RAW_DATA, "assumed"


def _preserve(full: Path, digest: str, size: Optional[int]) -> Optional[str]:
    """Copy the bytes into the content store. Returns the reason it did NOT.

    THIS IS THE HALF OF THE OVERWRITE BUG THE GRAPH DID NOT FIX. Yesterday's
    content-addressed node made the loss VISIBLE -- three runs, three nodes,
    two `supersedes` edges. The bytes were still destroyed. `versions_of` could
    name three contents and produce one, which is a better obituary and not a
    recovery.

    Content-addressed, so it is written once per distinct content however many
    runs touch it: the second and every later encounter cost one `stat`.
    """
    root = _content_store()
    if root is None:
        return "nostore"
    if size is None:
        return "unreadable"
    if size > _max_preserve_bytes():
        return "size"
    dest = root / digest[:2] / digest
    try:
        if dest.exists():
            # Deduplicated -- unless the lengths disagree, in which case the
            # truncated digest has collided and the store would hand back the
            # WRONG BYTES under a hash that promises otherwise. Refused and
            # named, because serving confidently wrong content is the failure
            # mode this whole module exists to prevent.
            return None if dest.stat().st_size == size else "collision"
        dest.parent.mkdir(parents=True, exist_ok=True)
        # Copy to a side name and rename, so a crash mid-copy cannot leave a
        # truncated file sitting at a digest that claims to be the whole thing.
        tmp = dest.with_name(f"{dest.name}.{os.getpid()}.part")
        shutil.copyfile(full, tmp)
        tmp.replace(dest)
    except OSError:
        logger.debug("run graph: could not preserve %s", full, exc_info=True)
        return "unwritable"
    return None


def _file_node(project_id: str, rel_path: str, *, basis: str,
               kind: str = FILE, derived: bool = False,
               given: bool = False) -> Optional[Node]:
    """A file AT ITS CONTENT, or None when there is nothing on disk to hash.

    An unhashable file is left out rather than recorded by path alone. A node
    keyed on a path is the bug this whole module exists to close -- it looks
    identical to a real one and silently changes meaning when somebody
    overwrites the file.

    THE REGISTRY IS THESE ATTRIBUTES, not a second table. Path, hash, creator,
    source inputs and creation step were already expressible -- the first two
    on the node, the last three as `produced_by` / `derived_from` edges. What a
    file node did not carry was WHAT IT IS and WHETHER ITS BYTES SURVIVE. Both
    go on here, beside the hash they belong to. A parallel `artifacts` table
    keyed on the same ids would be a second copy of the identity that is
    already content-addressed, and the copy is what drifts.
    """
    full = _resolve(project_id, rel_path)
    if full is None:
        return None
    digest = _digest(full)
    if digest is None:
        return None
    try:
        size = full.stat().st_size
    except OSError:
        size = None
    artifact_type, type_basis = classify(rel_path, derived=derived, given=given)
    skipped = _preserve(full, digest, size)
    return Node(
        id=f"file:{rel_path}@{digest[:12]}", kind=kind, label=rel_path,
        first_seen=basis,
        attrs={"path": rel_path, "sha256": digest, "bytes": size,
               "type": artifact_type, "typeBasis": type_basis,
               "preserved": skipped is None,
               # "" when it was preserved. Named when it was not, because
               # "we did not keep this" and "we kept this" differ by one
               # boolean and the reason is what tells a user whether to act.
               "preserveSkipped": skipped or ""},
    )


def _input_paths(args: Mapping[str, Any]) -> list[str]:
    out: list[str] = []
    for key in _INPUT_PATH_ARGS:
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            out.append(value.strip())
    return out


def _prior_versions(project_id: str, rel_path: str, node_id: str) -> list[str]:
    """Nodes already recorded at this path that are NOT this content.

    The `supersedes` edge comes from here. Asked of SQL rather than of a loaded
    graph because the previous version usually belongs to a different run, and
    a per-run object cannot see it.
    """
    rows = store.run_graph_nodes(project_id, FILE, label=rel_path)
    return [r["id"] for r in rows if r["id"] != node_id]


def _model_now() -> dict[str, Any]:
    """Provider and model, or empty when nothing has resolved one yet."""
    try:
        from app.engines.llm_factory import describe_active_model

        snapshot = describe_active_model()
    except Exception:  # pragma: no cover
        return {}
    return {
        "provider": snapshot.get("provider") or "",
        "model": snapshot.get("model") or "",
        "isMock": bool(snapshot.get("is_mock")),
    }


def _spend(scope: str) -> Optional[dict[str, Any]]:
    """The run's cumulative token ledger, or None when it cannot be read.

    None, not an empty dict, so the caller can tell "no ledger" from "a ledger
    reading zero" -- which is the distinction the `measured` flag on
    `TokenUsage` exists to protect and which a default of 0 would destroy.
    """
    if not scope:
        return None
    try:
        from app.engines.llm.budget import LEDGER

        return LEDGER.totals(scope).as_dict()
    except Exception:  # pragma: no cover
        return None


def _last_cumulative(project_id: str, run_id: str) -> int:
    """Total tokens as of this run's previous step, 0 before the first.

    Scoped to the run in SQL rather than filtered in Python, so the cost of
    recording step n does not grow with everything the project has ever done.
    """
    rows = store.run_graph_nodes(project_id, LLM_CALL, run_id=run_id)
    if not rows:
        return 0
    return int((rows[-1].get("attrs") or {}).get("cumulativeTotalTokens") or 0)


# ---------------------------------------------------------------------------
# writing — the three calls the loop makes, plus the one the pipeline makes
# ---------------------------------------------------------------------------
@_safe
def record_request(run_id: str, project_id: str, objective: str, *,
                   plan: Any = None, dataset_path: str = "") -> None:
    """Open the run's durable record: the request, its plan, its dataset.

    Opens the `runs` row too. That is deliberate coupling and not scope creep:
    the graph and the row are one record, written by one party, and splitting
    them across two callers is exactly how the row came to be missing.
    """
    store.create_run(run_id, project_id, objective or "agent run")
    basis = f"run:{run_id}"
    g = _fragment(project_id)
    request = g.add_node(Node(
        id=f"request:{run_id}", kind=REQUEST, label=(objective or "")[:400],
        first_seen=basis, attrs={"objective": objective or "", "runId": run_id}))
    if plan is not None:
        steps = getattr(plan, "steps", None)
        if steps is None and isinstance(plan, Mapping):
            steps = plan.get("steps")
        node = g.add_node(Node(
            id=f"plan:{run_id}", kind=PLAN,
            label=f"{len(steps or [])} planned step(s)", first_seen=basis,
            attrs={"steps": [str(s) for s in (steps or [])][:40]}))
        g.add_edge_quietly(Edge(source=node.id, target=request.id,
                                kind=PRODUCED_BY, basis=basis, directed=True))
    if dataset_path:
        # GIVEN, not derived: this is the file the run was handed, which is the
        # one structural fact available about a dataset nobody watched anyone
        # compute. It classifies `raw_data` on a basis of `structural`.
        node = _file_node(project_id, dataset_path, basis=basis, kind=DATASET,
                          given=True)
        if node is not None:
            g.add_node(node)
            g.add_edge_quietly(Edge(source=node.id, target=request.id,
                                    kind=USED_BY, basis=basis, directed=True))
    store.save_run_graph(project_id, run_id, g)


@_safe
def record_agent_step(run_id: str, project_id: str, step: Any, *,
                      scope: str = "", dataset_path: str = "") -> None:
    """One `agent_loop.Step`, as nodes and edges.

    Duck-typed on purpose: the only thing this needs of a step is the nine
    fields the per-step contract names, and binding to the class would make
    this module un-callable from the pipeline path, which needs to write into
    the same graph.

    IT DOES NOT WRITE THE `steps` TABLE, and it did for one revision, which is
    the more useful fact. `api/workflows._loop_step_record` already writes that
    row through the loop's `on_step` hook, shaped as an `InvestigationStep`
    with a title, a type and the run's authorship record, under the id
    `<run>-agent-<n>`. A second writer under `<run>-<n>` did not overwrite it,
    it DUPLICATED it in a poorer shape -- measured, as a `KeyError: 'title'`
    out of `test_agent_run_persists_steps_and_gates_its_answer`, because
    `project_steps` returned both.

    One writer per table. The graph node below carries strictly more than the
    row anyway: all nine contract fields, including the two the row never had.
    What remains open is that a script-driven run still leaves `steps` empty --
    see BUILD_RUNGRAPH.md Part VIII, and the reason it is a request rather than
    an edit is that `_loop_step_record` needs `agent` and `authored_already`,
    which belong to the caller, not to this module.
    """
    _record_step(
        run_id, project_id,
        seq=int(getattr(step, "index", 0)),
        tool=str(getattr(step, "tool", "") or "step"),
        args=dict(getattr(step, "args", None) or {}),
        ok=bool(getattr(step, "ok", False)),
        error_class=getattr(step, "error_class", None),
        duration_sec=float(getattr(step, "duration_sec", 0.0) or 0.0),
        produced=list(getattr(step, "produced", None) or []),
        grounding_kind=getattr(step, "grounding_kind", None),
        scope=scope,
        extra_inputs=[dataset_path] if dataset_path else [],
    )


@_safe
def record_pipeline_step(run_id: str, project_id: str, *, seq: int,
                         capability: str, args: Mapping[str, Any], ok: bool,
                         error_class: Optional[str], duration_sec: float,
                         produced: Iterable[str], label: str = "",
                         declared: Optional[Mapping[str, Any]] = None) -> None:
    """One executed pipeline step, into the SAME graph as an agent step.

    `PipelineEngine.run` already writes a correct run record; this adds the
    half it never had -- which file each step read and wrote, at what content
    -- and does it by calling the same builder the agent path calls, so the
    two paths cannot drift into two graph shapes.

    `args` VERSUS `declared`, AND THIS IS A SECURITY BOUNDARY, not a nicety.
    The caller's `args` are post-`credentials.resolve_references`: every
    `${NAME}` has become a live secret, and `pipeline_engine` resolves them at
    the last possible moment precisely so a secret "could [not] be written into
    a stored row by anything that touched `args` in between" -- its own words.
    This module is exactly that. So the RESOLVED args are used in memory to
    find and hash the files the step touched, and the DECLARED args, still
    holding `${NAME}`, are what gets stored. `declared=None` means the caller
    had nothing to resolve.
    """
    _record_step(
        run_id, project_id, seq=seq, tool=capability, args=dict(args or {}),
        stored_args=dict(declared if declared is not None else (args or {})),
        ok=ok, error_class=error_class, duration_sec=duration_sec,
        produced=list(produced or []), grounding_kind=None,
        # A capability step is not a model turn. `scope=""` yields cost None,
        # which reads as "not measured" -- correct, and not the same claim as
        # "this step was free".
        scope="", label=label,
    )


def _record_step(run_id: str, project_id: str, *, seq: int, tool: str,
                 args: Mapping[str, Any], ok: bool, error_class: Optional[str],
                 duration_sec: float, produced: list[str],
                 grounding_kind: Optional[str], scope: str,
                 label: str = "", extra_inputs: Optional[list[str]] = None,
                 stored_args: Optional[Mapping[str, Any]] = None) -> None:
    """The nine-field per-step contract, as a graph fragment.

    inputs / outputs / status / error class / cost / duration / model /
    files touched / evidence produced. All nine, in one place, for both
    execution paths.
    """
    basis = f"step-{seq}:{tool}"
    g = _fragment(project_id)

    read_paths = _input_paths(args) + list(extra_inputs or [])
    input_nodes: list[Node] = []
    for rel in dict.fromkeys(read_paths):
        node = _file_node(project_id, rel, basis=basis)
        if node is not None:
            input_nodes.append(g.add_node(node))

    written: list[tuple[Node, list[str]]] = []
    for rel in dict.fromkeys(produced):
        # `derived` IS THIS LOOP, not the input nodes, and the previous rule
        # contradicted the edge drawn nine lines below it.
        #
        # It read `derived=bool(input_nodes)` under the comment "a step that
        # wrote one out of nothing this registry saw did not [compute it]".
        # That sentence is false, and `classify`'s own docstring is what
        # convicts it: `assumed` is defined there as "a data file with NO
        # RECORDED PRODUCER ... called raw on the ASSUMPTION that nothing
        # derived it". Every file in THIS loop gets a `produced_by` edge to
        # this step a few lines down, so the producer IS recorded and the
        # precondition of `assumed` is violated by the same call that writes
        # it. Measured on the live corpus before the change: 4 of the 13 file
        # nodes the graph says a step produced were filed `raw_data` /
        # `assumed` -- all four written by `run_python`, whose args carry code
        # and no path, so `_input_paths` resolved nothing.
        #
        # THE RELAXATION, NAMED. `derived` now means "the registry watched this
        # step write it", not "the registry saw its inputs". A tool that writes
        # a file it did NOT compute -- an acquire/download step -- is therefore
        # newly called `cleaned_data`. Priced on the corpus: 0 of 167 file
        # nodes. The one `fetch_source` node that wrote a file also read one,
        # so it was already `derived=True` and does not move.
        #
        # `TRANSFORM` twelve lines down is UNCHANGED and still keys on
        # `input_nodes`: "this step wrote a file" and "this step turned one
        # file into another" are different observations, and only the second
        # one is a transform. So a file may be `cleaned_data` on a step the
        # graph calls an ordinary `tool_call`, which is the honest pair -- we
        # watched it be written, we did not watch what went in.
        node = _file_node(project_id, rel, basis=basis, derived=True)
        if node is not None:
            prior = _prior_versions(project_id, rel, node.id)
            written.append((g.add_node(node), prior))

    # A step that read a file and wrote one IS a transform, whatever it is
    # called. Decided structurally so the lineage kind cannot be wrong about a
    # tool this table has never heard of.
    kind = _KIND_BY_TOOL.get(tool) or (TRANSFORM if input_nodes and written else TOOL_CALL)

    spend = _spend(scope)
    cumulative = int((spend or {}).get("total_tokens") or 0)
    previous = _last_cumulative(project_id, run_id) if spend else 0
    call = None
    model = _model_now() if spend is not None else {}
    if spend is not None:
        call = g.add_node(Node(
            id=f"llm:{run_id}:{seq}", kind=LLM_CALL,
            label=model.get("model") or model.get("provider") or "model call",
            first_seen=basis,
            attrs={
                # THE TWO ABSENT CONTRACT FIELDS. Both were computed by the
                # process and discarded; neither is inferred here.
                "model": model.get("model") or "",
                "provider": model.get("provider") or "",
                "isMock": model.get("isMock", False),
                "costTokens": max(0, cumulative - previous),
                "cumulativeTotalTokens": cumulative,
                "calls": spend.get("calls"),
                "inputTokens": spend.get("input_tokens"),
                "outputTokens": spend.get("output_tokens"),
                # False means the numbers are a chars/4 estimate. Carried so a
                # cost comparison cannot silently mix measured and guessed.
                "measured": spend.get("measured", False),
            }))

    node = g.add_node(Node(
        id=f"step:{run_id}:{seq}", kind=kind, label=label or tool, first_seen=basis,
        attrs={
            "tool": tool, "seq": seq, "runId": run_id,
            "status": "ok" if ok else "failed",
            "errorClass": error_class or "",
            "durationSec": round(float(duration_sec), 3),
            # Truncated, because an argument can carry a whole file. The keys
            # are complete; only the values are cut.
            #
            # `stored_args`, NOT `args`. On the pipeline path `args` has been
            # through `credentials.resolve_references` and holds live secrets;
            # what is written down is the declared form, still carrying
            # `${NAME}`. See `record_pipeline_step`.
            "inputs": {k: (v[:400] if isinstance(v, str) else v)
                       for k, v in list((stored_args if stored_args is not None
                                         else args).items())[:20]},
            "filesRead": [n.label for n in input_nodes],
            "filesWritten": [n.label for n, _ in written],
            # What the anti-hallucination ledger admitted this step's output
            # as, "" for nothing. BUILDER-2's claim -> evidence edges attach
            # here; this builder writes no `supports` or `refutes` edge.
            "evidence": grounding_kind or "",
            # The cost of the model turn that CHOSE this step, repeated on the
            # step so a cost query is one table scan rather than a join.
            # Absent -- not zero -- when no ledger was readable.
            "costTokens": (max(0, cumulative - previous) if spend is not None else None),
            "model": (model.get("model") or "") if spend is not None else None,
        }))

    if call is not None:
        g.add_edge_quietly(Edge(source=node.id, target=call.id, kind=PRODUCED_BY,
                                basis=basis, directed=True))
        g.add_edge_quietly(Edge(source=f"request:{run_id}", target=call.id,
                                kind=USED_BY, basis=basis, directed=True))
    for n in input_nodes:
        g.add_edge_quietly(Edge(source=n.id, target=node.id, kind=USED_BY,
                                basis=basis, directed=True))
    for n, prior in written:
        g.add_edge_quietly(Edge(source=n.id, target=node.id, kind=PRODUCED_BY,
                                basis=basis, directed=True))
        for src in input_nodes:
            g.add_edge_quietly(Edge(source=n.id, target=src.id, kind=DERIVED_FROM,
                                    basis=basis, directed=True))
        for old in prior:
            # The overwrite, recorded instead of performed. Both versions keep
            # their own node and the arrow says which came second.
            g.add_node(Node(id=old, kind=FILE, label=n.label, first_seen=basis))
            g.add_edge_quietly(Edge(source=n.id, target=old, kind=SUPERSEDES,
                                    basis=basis, directed=True))
    store.save_run_graph(project_id, run_id, g)


def _unattested(project_id: str, run_id: str) -> list[dict[str, Any]]:
    """Files this run read or wrote whose bytes no longer match the record.

    Reads the run's OWN slice of the graph rather than the result object,
    because both execution paths already wrote `filesRead` / `filesWritten`
    there and neither passes them to this call. One query, no new plumbing, and
    the pipeline path gets the check for free.
    """
    paths: list[str] = []
    try:
        g = store.load_run_graph(project_id, run_id)
    except Exception:  # pragma: no cover - defensive
        return []
    for node in g.nodes:
        attrs = node.attrs or {}
        for key in ("filesRead", "filesWritten"):
            for p in attrs.get(key) or []:
                if isinstance(p, str) and p not in paths:
                    paths.append(p)
    out = []
    for rel in paths:
        verdict = attest(project_id, rel)
        if verdict["verdict"] != REGISTERED:
            out.append({"path": rel, "verdict": verdict["verdict"],
                        "recoverable": verdict.get("recoverable", False)})
    return out


#: An abandonment reason that is the RUN's to answer for, rather than the
#: workspace's or a failure's. Named once so the query and its readers cannot
#: drift apart on which of the three verdicts is the accusation.
UNEXPLAINED = "unexplained"


def _obligations(result: Any) -> list[dict[str, Any]]:
    """The run's unsatisfied plan steps, as the loop already classified them.

    READ, not re-derived. `AgentLoop.divergence_report` owns the judgement and
    has the two facts it needs -- which planned steps were ticked off, and
    which tools were ever reachable -- neither of which survives into this
    module. A second opinion here would be the defect pattern this codebase
    keeps paying for, and it would disagree first on the failure path.
    """
    out = []
    for d in list(getattr(result, "divergence", None) or [])[:40]:
        if not isinstance(d, Mapping) or d.get("kind") != "abandoned":
            continue
        out.append({
            "planStep": d.get("planStep"),
            "action": d.get("action"),
            # Absent rather than guessed. A record written by an older loop has
            # no reason, and defaulting it to `unexplained` would manufacture
            # an accusation out of a missing field.
            "reason": d.get("reason"),
            "purpose": str(d.get("purpose") or "")[:400],
            "detail": str(d.get("detail") or "")[:400],
        })
    return out


def obligations(project_id: str, run_id: str, *,
                unexplained_only: bool = False) -> list[dict[str, Any]]:
    """What this run selected and did not use, and why not.

    The query half of the attribute above. `unexplained_only` narrows it to the
    abandonments the run itself has to answer for -- a capability that was
    offered, never called and never failed. The other two reasons are the
    harness reporting its own limits and are NOT filtered out by default,
    because "the workspace never offered it" is the more useful answer to
    "why is this missing" and hiding it is how a report starts reading like an
    accusation.
    """
    try:
        g = store.load_run_graph(project_id, run_id)
    except Exception:  # pragma: no cover - defensive
        return []
    for node in g.nodes:
        if node.id != f"output:{run_id}":
            continue
        rows = list((node.attrs or {}).get("obligations") or [])
        return [r for r in rows
                if not unexplained_only or r.get("reason") == UNEXPLAINED]
    return []


#: How a mint site addresses the observation it recorded: `step-<n>:<tool>`,
#: sometimes with a third segment (`step-4:test_hypothesis:adjusted`). Twelve
#: call sites use it. `EvidenceLedger.ref_for` falls back to `<kind>#<index>`
#: for an item nobody named, and THAT shape addresses nothing in this graph --
#: see `_bind_claims` for why it gets no node rather than a dangling one.
_REF_TO_STEP = re.compile(r"^step-(\d+):")


def _bind_claims(g: Graph, run_id: str, project_id: str, output_id: str,
                 verdicts: Iterable[Mapping[str, Any]], *, basis: str) -> int:
    """The gate's verdicts as `claim` nodes, bound to the evidence they cite.

    THE TWO KINDS THAT WERE DECLARED AND WRITTEN BY NOTHING. `NODE_KINDS` has
    held `claim` and `evidence`, and `EDGE_KINDS` `supports` and `refutes`,
    since this module landed; the corpus rebuilt on 2026-09-20 holds 1,204
    nodes and **zero of either kind**. The contract BUILD_RUNGRAPH Part IX
    wrote for whoever filled them is honoured here exactly: the claim node
    carries `(kind, text, span)` from `ClaimVerdict.to_dict()`, the evidence
    node id **is** the `supporting_ref` verbatim with nothing slugged, the edge
    is `supports` where the verdict is grounded and `refutes` where the
    evidence contradicts it, and a verdict with no ref gets **no edge** --
    BUILDER-2's measured 105-of-993 grounded verdicts that legitimately have
    nothing to cite are claim nodes with no `supports` edge, which is the
    correct graph and not a gap to fill.

    NOTHING HERE JUDGES ANYTHING. Every field is the gate's own answer,
    relayed. This module does not read the answer text, does not score a
    sentence and does not decide what is supported; a second opinion on that
    question is the defect class this codebase pays for most often.

    AN EVIDENCE NODE IS ONLY MINTED WHEN ITS REF RESOLVES. A ref of the shape
    `step-<n>:...` names a step this graph already holds, so the node gets a
    `produced_by` edge to that step and a reader can walk claim -> evidence ->
    step -> the files at their content hashes. `ref_for`'s unnamed-item
    fallback (`<kind>#<index>`) names a position in a ledger that died with the
    loop: a node under that id would be an address pointing at nothing, which
    is a dead reference this project has shipped before. That claim keeps the
    ref as an attribute and says `supportingRefResolved: false`, so the fact
    that it cited something unresolvable is recorded rather than dressed up as
    a binding.

    Returns how many claim nodes were written, for the caller's own attribute.
    """
    written = 0
    for v in list(verdicts)[:200]:
        if not isinstance(v, Mapping):
            continue
        text = str(v.get("text") or "").strip()
        if not text:
            continue
        span = list(v.get("span") or [])
        # The SPAN is in the id, not just the text. Two sentences of an answer
        # can be byte-identical and are two claims; keying on the text alone
        # would merge them and silently halve the count the gate reported.
        cid = f"claim:{run_id}:{span[0] if span else 0}-{span[1] if len(span) > 1 else 0}"
        ref = v.get("supporting_ref")
        ref = str(ref).strip() if ref else ""
        match = _REF_TO_STEP.match(ref) if ref else None
        step_id = f"step:{run_id}:{int(match.group(1))}" if match else ""
        resolved = bool(step_id) and g.node(step_id) is not None
        claim = g.add_node(Node(
            id=cid, kind=CLAIM, label=text[:400], first_seen=basis,
            attrs={
                "kind": v.get("kind"),
                "text": text[:2000],
                "span": span,
                "verdict": v.get("verdict"),
                "reason": str(v.get("reason") or "")[:400],
                "blocks": bool(v.get("blocks")),
                "unresolved": bool(v.get("unresolved")),
                "provenance": v.get("provenance"),
                "runId": run_id,
                "supportingRef": ref or None,
                # STATED, not implied by the absence of an edge. "cited
                # nothing" and "cited something this graph cannot resolve" are
                # different facts about a claim and a reader needs both.
                "supportingRefResolved": resolved,
            }))
        written += 1
        g.add_edge_quietly(Edge(source=claim.id, target=output_id,
                                kind=PRODUCED_BY, basis=basis, directed=True))
        if not resolved:
            continue
        ev = g.add_node(Node(
            id=ref, kind=EVIDENCE, label=ref, first_seen=basis,
            attrs={"ref": ref, "runId": run_id, "step": step_id}))
        g.add_edge_quietly(Edge(source=ev.id, target=step_id, kind=PRODUCED_BY,
                                basis=basis, directed=True))
        # CONTRADICTED is the only verdict that means the recorded observation
        # says otherwise. UNGROUNDED and UNVERIFIABLE are the ABSENCE of a
        # binding, not a negative one, and drawing `refutes` for them would put
        # an arrow in the most persuasive artifact this product renders that no
        # judge asserted.
        kind = REFUTES if str(v.get("verdict")) == "contradicted" else SUPPORTS
        g.add_edge_quietly(Edge(source=claim.id, target=ev.id, kind=kind,
                                basis=basis, directed=True))
    return written


@_safe
def record_result(run_id: str, project_id: str, result: Any,
                  objective: str = "") -> None:
    """The answer, wired to the steps that produced it, and the run closed out.

    Every exit routes here -- finished, the step ceiling, a spent budget, a
    provider dropping out -- because `AgentLoop.run` has exactly one return.
    """
    answer = getattr(result, "answer", None)
    steps = list(getattr(result, "steps", None) or [])
    status = getattr(result, "run_status", "complete")
    basis = f"run:{run_id}"
    gate = getattr(result, "gate", None)
    # `verdicts` FILTERED ON `blocks`, NOT `gate["blocking"]`. MEASURED at
    # `f381078`: `GateResult.to_dict()` emits `safe`, `vacuous`, `confidence`,
    # `summary`, `claims_checked`, `blocking_count` and `verdicts` -- there has
    # never been a `blocking` key, so `dict.get` returned None and EVERY output
    # node this module has ever written carries `blockedBy: []`. A withheld
    # answer recorded no reason for being withheld.
    #
    # `run_health`'s own docstring records this exact defect, at this exact key,
    # in a different module ("this module read `gate['blocking']`, a key
    # `to_dict()` has never emitted"). It was reintroduced here. `blocks` is the
    # per-verdict flag `ClaimVerdict.to_dict()` emits and is the one the gate's
    # own `blocking` property is computed from.
    blocked = ([v for v in (gate.get("verdicts") or [])
                if isinstance(v, Mapping) and v.get("blocks")][:20]
               if isinstance(gate, Mapping) else [])
    g = _fragment(project_id)
    request = g.add_node(Node(
        id=f"request:{run_id}", kind=REQUEST, label=(objective or "")[:400],
        first_seen=basis))
    node = g.add_node(Node(
        id=f"output:{run_id}", kind=OUTPUT, label=(answer or "")[:400],
        first_seen=basis,
        attrs={
            "answer": answer or "",
            "answerProducer": getattr(result, "answer_producer", None)
            or ("harness_partial" if str(getattr(result, "stopped_reason", "")).endswith("_partial")
                else ("none" if not answer else "model")),
            "status": status,
            "stoppedReason": getattr(result, "stopped_reason", ""),
            "evidenceCount": getattr(result, "evidence_count", None),
            "gateRefusals": getattr(result, "gate_refusals", None),
            # The full gate verdict summary belongs on the durable output node.
            # Readers need `safe`, `certifiable`, `blocking_count` and the
            # checked-claim count, not only this module's derived `blockedBy`
            # slice. Without this, a run with no blockers was indistinguishable
            # from a writer that forgot to persist the gate at all.
            "gate": gate if isinstance(gate, Mapping) else None,
            "usage": getattr(result, "usage", None) or {},
            # The gate's verdicts as an ATTRIBUTE, not as a node. A withheld
            # answer needs to say why it was withheld; it does not need a node
            # of a kind another builder owns.
            "blockedBy": blocked,
            # EVERY FILE THIS RUN TOUCHED WHOSE BYTES ARE NO LONGER THE BYTES
            # IT RECORDED, checked at the moment the answer was formed. Empty
            # is the normal case and is itself the useful fact: the answer
            # stands on content the registry can still account for.
            #
            # Recorded, NOT refused. An answer is not withheld because a file
            # moved -- that is the allow-list failure this design exists to
            # avoid. What changes is that "the output was overwritten while the
            # run was still reasoning about it" stops being invisible.
            "unattested": _unattested(project_id, run_id),
            # WHAT THE RUN SAID IT WOULD MEASURE AND DID NOT, with the
            # harness's own reason for each. An ATTRIBUTE and not an edge, and
            # the choice is the point:
            #
            # `blocked_by` means "what stopped it", and an abandoned plan step
            # did not stop this answer -- the answer was written anyway, on
            # less. Drawing that arrow would put a claim in the most
            # persuasive artifact this product renders that no step observed.
            # An obligation nobody discharged is the ABSENCE of an edge; the
            # rows above already carry every edge that DID happen, and the
            # satisfied plan steps are exactly the tool_calls the output is
            # `produced_by`. So there is nothing here to draw, and 12 node
            # kinds and 7 edge kinds stay 12 and 7.
            #
            # It lands on the OUTPUT node rather than on `plan:<run>` because
            # `store.save_run_graph` writes node attrs ONCE, by the first
            # observation -- the plan node was written by `record_request` and
            # an update there would be silently dropped. This node is created
            # here, so this is the first observation of it.
            "obligations": _obligations(result),
            # WHICH WRITER WROTE THIS NODE. See OUTPUT_RECORD_VERSION.
            "recordVersion": OUTPUT_RECORD_VERSION,
            # WHAT THE ASK COMMITTED TO AND WHETHER THE ANSWER MET IT, and WHAT
            # THE MODEL SAID EACH FIGURE ANSWERS. Both are computed at
            # `AgentLoop.run`'s one return, a few lines before this call, and
            # both died there: `to_dict()` carried them to an API that spread it,
            # `workflows.py` overwrote the contract with the question string, and
            # THIS -- the only writer that touches the durable graph -- persisted
            # neither. Measured on the corpus: `select count(*) from runs where
            # state like '%"objective": {%'` -> 0 of 87.
            #
            # ATTRIBUTES OF THE REQUEST'S ANSWER, NOT A NODE KIND. BUILDER-X1
            # argued `objective` / `answer_target` / `candidate_claim` down when
            # item 17 asked for them: `REQUEST` already exists and the contract
            # is an attribute of the request. 12 node kinds and 7 edge kinds
            # since this module landed; still 12 and 7. They land on the OUTPUT
            # node rather than on `request:<run>` for `obligations`' reason --
            # `store.save_run_graph` writes node attrs ONCE by the first
            # observation, `record_request` already wrote the request node, and
            # an update there is silently dropped.
            #
            # VERBATIM, UNDER THE NAMES THE LOOP FILED THEM, and nothing here
            # counts, rolls up or re-checks. `objective.check` is not called;
            # every row is the row the engine returned, `status` and all, so
            # `UNCHECKED` stays first-class and a VIOLATED slot stays a finding
            # carrying the engine's own `detail`. A stored share would be a
            # second source for a fact sitting beside it, which is how two
            # sources of one fact begin to disagree.
            #
            # `bindings` carries `grounded` / `slotDeclared` / `slotVerified` as
            # the three separate keys the loop wrote. `slotVerified` is None on
            # every row because nothing in this repository can compute one; a
            # writer that folded the declaration into it would be doing the
            # damage the read path exists to prevent, one layer below where
            # anybody would look for it.
            #
            # `None` MEANS THE RUN FILED NOTHING, and `recordVersion` above is
            # how that is told apart from a writer that could not write it.
            "objective": getattr(result, "objective", None),
            "bindings": getattr(result, "bindings", None),
        }))
    g.add_edge_quietly(Edge(source=node.id, target=request.id, kind=PRODUCED_BY,
                            basis=basis, directed=True))
    # THE STEP NODES FIRST, then the claims. `_bind_claims` mints an `evidence`
    # node only where its ref resolves to a step IN THIS GRAPH, and the loop
    # below is what puts the step ids in it -- binding before it ran would
    # resolve nothing on a fragment and silently write every claim as
    # unresolved.
    # A step that SUCCEEDED is a route from the request to the answer; one that
    # FAILED is what stood in the way. Two edge kinds, same shape, so "why did
    # this stop" and "what is this standing on" are one traversal apart.
    #
    # BOTH POINT AT THE STEP, and never at a node invented to hold an error
    # string. `blocked_by` used to target an `error:<class>` node of kind
    # `claim`, which collided head-on with BUILDER-2's committed claim nodes --
    # his are answer sentences carrying `(kind, text, span)`, and `of_kind
    # (CLAIM)` would have returned both to every consumer of either. The error
    # class was already on the step's own `errorClass` attribute, so the node
    # bought a collision and no fact.
    for step in steps:
        sid = f"step:{run_id}:{int(getattr(step, 'index', 0))}"
        g.add_node(Node(id=sid, kind=TOOL_CALL,
                        label=str(getattr(step, "tool", "")), first_seen=basis))
        g.add_edge_quietly(Edge(
            source=node.id, target=sid,
            kind=PRODUCED_BY if getattr(step, "ok", False) else BLOCKED_BY,
            basis=basis, directed=True))
    _bind_claims(g, run_id, project_id, node.id,
                 (gate.get("verdicts") or []) if isinstance(gate, Mapping) else [],
                 basis=basis)
    store.save_run_graph(project_id, run_id, g)
    store.save_run_state(run_id, getattr(result, "state", None) or {})
    store.finish_run(run_id, status,
                     getattr(result, "stopped_detail", None) if status != "complete" else None)


@_safe
def record_pipeline_run(run_id: str, project_id: str,
                        summary: Mapping[str, Any]) -> None:
    """A `PipelineEngine.run` summary, as the request and output of one run.

    THE SUMMARY IS NOT REPLACED. It is still written to `pipeline_runs`
    unchanged, and every field this reads is one it already carried. What the
    graph adds is the edges: which request, which steps, and -- through
    `record_pipeline_step` -- which version of which file.
    """
    basis = f"run:{run_id}"
    g = _fragment(project_id)
    request = g.add_node(Node(
        id=f"request:{run_id}", kind=REQUEST,
        label=f"replay {summary.get('pipelineId') or ''} "
              f"v{summary.get('version') or ''}".strip(),
        first_seen=basis,
        attrs={"pipelineId": summary.get("pipelineId"),
               "version": summary.get("version"),
               # The provenance the pipeline record already carried, kept on
               # the node so a lineage walk does not have to join back out.
               "datasetSha256": summary.get("datasetSha256"),
               "datasetRowCount": summary.get("datasetRowCount")}))
    node = g.add_node(Node(
        id=f"output:{run_id}", kind=OUTPUT,
        label=str(summary.get("status") or ""), first_seen=basis,
        attrs={"status": summary.get("status"),
               "outputValue": summary.get("outputValue"),
               "stepsRun": summary.get("stepsRun"),
               "stepsTotal": summary.get("stepsTotal"),
               "durationSec": summary.get("durationSec"),
               "failedAtStep": summary.get("failedAtStep")}))
    g.add_edge_quietly(Edge(source=node.id, target=request.id, kind=PRODUCED_BY,
                            basis=basis, directed=True))
    for result in summary.get("results") or []:
        if not isinstance(result, Mapping):
            continue
        sid = f"step:{run_id}:{result.get('index')}"
        g.add_node(Node(id=sid, kind=TOOL_CALL,
                        label=str(result.get("capability") or ""), first_seen=basis))
        kind = PRODUCED_BY if result.get("ok") else BLOCKED_BY
        g.add_edge_quietly(Edge(source=node.id, target=sid, kind=kind,
                                basis=basis, directed=True))
    store.save_run_graph(project_id, run_id, g)


# ---------------------------------------------------------------------------
# reading — the question the graph exists to answer
# ---------------------------------------------------------------------------
def why(project_id: str, node_id: str, *, max_depth: int = 6) -> list[list[str]]:
    """Every chain from a request to this node, shortest first.

    "Where did this come from" is a path query and this is it. The project
    graph, not one run's slice: a file this run read was written by an earlier
    run, and scoping the walk to one run is how a lineage question comes back
    empty and looks like an answer.
    """
    g = store.load_run_graph(project_id)
    out: list[list[str]] = []
    for root in g.of_kind(REQUEST):
        out.extend(g.paths(root.id, node_id, max_depth=max_depth))
    return sorted(out, key=len)


def trace_answer(project_id: str, run_id: str, *, max_depth: int = 6) -> list[list[str]]:
    """Every chain from a request to THIS RUN'S answer."""
    return why(project_id, f"output:{run_id}", max_depth=max_depth)


def output_attrs(project_id: str, run_id: str) -> dict[str, Any]:
    """What this run RECORDED about its own result, or `{}`.

    THE SECOND CARRIER, named once. `runs.state` has two writers with two
    meanings — `record_result` saves the per-run counters, `api/workflows` saves
    the whole result — so a reader that lifts a key out of the blob alone reads
    a fact about the WRITER as a fact about the run. Measured over 291 live
    runs: `pipelineId` present on 4, `preRegistration` on 4, `bindings.cites`
    on **0**, a key that has never been written to that column at all.

    `record_result` writes all of them onto the output node on every path,
    because it is the one writer both execution paths go through. So the node
    is preferred and the blob is the fallback — not the other way round, and
    not merged: two carriers of one fact must have a stated precedence or they
    become two facts. `api/runs.py` stated that precedence inline first; this
    is the same rule with one spelling, because a second spelling of it is how
    the four readers drifted apart in the first place.

    Nothing is COMPUTED here. This reads a second recorded location for an
    already-filed fact; it never re-derives one.
    """
    try:
        node = store.load_run_graph(project_id, run_id).node(f"output:{run_id}")
    except Exception:  # a run with no graph is a run with no second carrier
        return {}
    return dict(getattr(node, "attrs", None) or {}) if node else {}


def unchanged_since(project_id: str, run_id: str, seq: int) -> Optional[bool]:
    """Do the files the step at `seq` touched still hold the bytes it saw?

    `True` every recorded input and output of that step still attests at the
    exact content the graph wrote down. `False` at least one does not --
    rewritten, deleted, or holding a version the step never saw. **`None` means
    the graph has nothing to say**, and that is a third answer rather than a
    polite `False`: a step with no recorded file at either end (a glob, a
    script reading a path its arguments never name) is not "changed", it is
    unobserved, and a caller that reads silence as a verdict is the defect this
    module's own header warns about.

    WHY A CALLER WANTS THIS. "Is this the same call?" and "would it return the
    same thing?" are different questions, and comparing two observations
    answers neither reliably -- a tool whose output carries a fact about the
    RUN (how many tests have been corrected for, how many bytes have been read)
    prints differently on a second identical call over identical data. The
    durable answer is the one this graph already holds: what content each step
    actually stood on. `attest` re-hashes, so the verdict is true at the moment
    it is read and not at the moment it was written.

    OUTPUTS AS WELL AS INPUTS, deliberately. A step whose output has since been
    deleted has a real reason to run again, and asking only about inputs would
    report "nothing changed" over a missing file the caller is about to need.
    Same paths, same verdict rule and same `attest` call as `_unattested`,
    which asks this question of a whole run.

    THE PROJECT GRAPH, NOT THE RUN SLICE, AND THIS WAS MEASURED THE WRONG WAY
    ROUND FIRST. `load_run_graph(project, run)` filters on the run that FIRST
    OBSERVED each row -- its own docstring says so, and says the unfiltered
    graph "is the one to walk when the question crosses runs, which every
    lineage question does". A `file` node is written ONCE per content, by
    whichever run saw those bytes first, and `save_run_graph`'s upsert does not
    move `run_id`. So the second run to read an unchanged file gets the step
    node and the `used_by` edge in its slice and NOT the file node the edge
    points at -- and this function returned `None` for every such step.

    Measured, driving a real twelve-step repeating run against a store that
    already held the file: every call returned `None` and the guard never
    fired. Against a store where the run was the first observer, the same code
    returned `True` -- which is exactly the shape a green test suite cannot
    see, because a test gives each case a fresh project. The regression is
    `test_a_file_an_earlier_run_saw_first_is_still_this_steps_file`.

    The unfiltered read is the whole project's graph, which is the ceiling
    here: it is paid only on a call whose fingerprint already matched an
    earlier step, never on an ordinary step, against a loop whose own measured
    cost is ~27 seconds a step of model round-trip.
    """
    try:
        g = store.load_run_graph(project_id)
    except Exception:  # pragma: no cover - defensive; a read must not raise
        return None
    step_id = f"step:{run_id}:{int(seq)}"
    by_id = {n.id: n for n in g.nodes}
    if step_id not in by_id:
        return None
    # BY EDGE, NOT BY THE `filesRead` ATTRIBUTE. The attribute carries paths;
    # the edge carries the FILE NODE, whose id and `sha256` are the content the
    # step stood on. A path is exactly the identity this module refuses to use.
    wanted: dict[str, str] = {}
    for edge in g.edges:
        if edge.target != step_id or edge.kind not in (USED_BY, PRODUCED_BY):
            continue
        node = by_id.get(edge.source)
        if node is None or node.kind not in (FILE, DATASET):
            continue
        sha = str((node.attrs or {}).get("sha256") or "")
        if sha:
            wanted[node.label] = sha
    if not wanted:
        return None
    for rel, sha in wanted.items():
        if attest(project_id, rel, sha).get("verdict") != REGISTERED:
            return False
    return True


def versions_of(project_id: str, rel_path: str) -> list[dict[str, Any]]:
    """Every content this path has ever held, oldest first.

    The answer to "three runs, one file": there are three, and here they are.

    Both kinds, because the file run 7 was HANDED (`dataset`) is the file run 3
    WROTE (`file`) often enough that asking for one is how a version history
    comes back one entry short.
    """
    rows = (store.run_graph_nodes(project_id, FILE, label=rel_path)
            + store.run_graph_nodes(project_id, DATASET, label=rel_path))
    # By INSERTION ORDER, not by timestamp. `datetime('now')` ties at one
    # second and two versions of a small file are written well inside one.
    return sorted(rows, key=lambda r: r.get("seq") or 0)


def preserved_artifact_for_run(project_id: str, rel_path: str, run_id: str) -> Optional[Path]:
    graph = store.load_run_graph(project_id)
    matching: list[dict[str, Any]] = []
    for version in versions_of(project_id, rel_path):
        for step_id, _ in graph.neighbours(version["id"], kinds={PRODUCED_BY}):
            step = graph.node(step_id)
            if step and step.attrs.get("runId") == run_id:
                matching.append(version)
                break
    return _preserved_path(matching[-1]) if matching else None


# ---------------------------------------------------------------------------
# THE REGISTRY'S THREE QUESTIONS
#
# "Prevent untracked files from becoming evidence" is the load-bearing clause
# and it is two-sided. The obvious reading -- refuse to let a run cite a file
# that is not registered -- is an ALLOW-LIST, and an allow-list fails closed.
# That is not a hypothetical here: last round a correct answer was thrown away
# because it had been written to a `.txt`, and the fix was inverting the
# allow-list to a deny-list. Build the obvious reading and the first legitimate
# run that writes somewhere unexpected loses its answer.
#
# So nothing below blocks anything. `attest` ANSWERS. It returns one of five
# verdicts and lets the caller decide, and the enforcement it makes possible is
# the one that could not exist before: the difference between "this path is
# tracked" and "the bytes at this path right now are bytes a run produced".
# ---------------------------------------------------------------------------
REGISTERED = "registered"    # the bytes now on disk are bytes a run recorded
MODIFIED = "modified"        # this path is tracked; THESE bytes never were
SUPERSEDED = "superseded"    # recorded -- but not the version that was asked for
UNTRACKED = "untracked"      # a real file no run ever recorded
MISSING = "missing"          # nothing on disk at all

VERDICTS = frozenset({REGISTERED, MODIFIED, SUPERSEDED, UNTRACKED, MISSING})


def attest(project_id: str, rel_path: str,
           expect_sha: Optional[str] = None) -> dict[str, Any]:
    """Is the file at this path, RIGHT NOW, something a run produced?

    THE VERDICT IS ABOUT THE BYTES, NOT THE PATH, and that is the entire point.
    A registry that answers "yes, that path is tracked" reports full coverage
    over a file somebody opened in a spreadsheet and saved. The bytes are
    re-hashed on every call and compared against what was recorded.

    `modified` versus `untracked` are kept apart because they are different
    problems with different owners. `untracked` is a file nobody watched --
    common, often fine, and the normal state of anything a sandboxed script
    wrote outside the paths its arguments named. `modified` is a tracked path
    holding content no run ever produced, which is someone editing an output
    between the run and the review, and it is the dangerous one.

    `superseded` needs `expect_sha`: the content is perfectly well recorded, it
    is simply not the version the caller is citing. A four-month-old conclusion
    checked against today's file gets this, and it is the verdict the three-
    runs-one-file case has been silently returning as success for the life of
    the project.
    """
    known = {str((n["attrs"] or {}).get("sha256") or ""): n
             for n in versions_of(project_id, rel_path)}
    known.pop("", None)
    full = _resolve(project_id, rel_path)
    if full is None:
        # MISSING is the deletion case, and "can I get it back" is the only
        # question worth answering about it. A specific version if one was
        # cited; otherwise any recorded version at all.
        wanted = ([known[expect_sha]] if expect_sha and expect_sha in known
                  else list(known.values()))
        return {"path": rel_path, "verdict": MISSING, "sha256": None,
                "knownVersions": len(known),
                "recoverable": any(_preserved_path(n) for n in wanted)}
    digest = _digest(full)
    if digest is None:
        return {"path": rel_path, "verdict": UNTRACKED, "sha256": None,
                "knownVersions": len(known), "recoverable": False}
    if digest not in known:
        return {"path": rel_path,
                "verdict": MODIFIED if known else UNTRACKED,
                "sha256": digest, "knownVersions": len(known),
                "recoverable": False}
    if expect_sha and expect_sha != digest:
        return {"path": rel_path, "verdict": SUPERSEDED, "sha256": digest,
                "knownVersions": len(known),
                "recoverable": expect_sha in known
                and _preserved_path(known[expect_sha]) is not None}
    node = known[digest]
    return {"path": rel_path, "verdict": REGISTERED, "sha256": digest,
            "nodeId": node["id"], "type": (node["attrs"] or {}).get("type"),
            "typeBasis": (node["attrs"] or {}).get("typeBasis"),
            "knownVersions": len(known),
            "recoverable": _preserved_path(node) is not None}


def _preserved_path(node: Mapping[str, Any]) -> Optional[Path]:
    """Where this node's bytes are kept, or None if they are not kept."""
    attrs = node.get("attrs") or {}
    digest = str(attrs.get("sha256") or "")
    root = _content_store()
    if not digest or root is None:
        return None
    candidate = root / digest[:2] / digest
    return candidate if candidate.exists() else None


def describe(project_id: str, rel_path: str) -> dict[str, Any]:
    """WHERE DID THIS TABLE COME FROM. Every version, with its whole record.

    The user's question, as one call, because it was four functions with no
    caller and a reviewer holding a CSV is not going to compose them. Per
    version: path, hash, TYPE, the step that created it, the run that step
    belonged to, the files it was derived from, what it superseded, and whether
    its bytes can still be produced.

    One graph load and no per-version query: the join is in memory over a
    project's own rows, which is the size this is designed for.
    """
    g = store.load_run_graph(project_id)
    out: list[dict[str, Any]] = []
    for row in versions_of(project_id, rel_path):
        attrs = row.get("attrs") or {}
        node_id = row["id"]
        creators = [t for t, _ in g.neighbours(node_id, kinds={PRODUCED_BY})]
        sources = [t for t, _ in g.neighbours(node_id, kinds={DERIVED_FROM})]
        replaced = [t for t, _ in g.neighbours(node_id, kinds={SUPERSEDES})]
        step = g.node(creators[0]) if creators else None
        out.append({
            "nodeId": node_id,
            "path": attrs.get("path") or rel_path,
            "sha256": attrs.get("sha256"),
            "bytes": attrs.get("bytes"),
            "type": attrs.get("type") or UNKNOWN,
            "typeBasis": attrs.get("typeBasis") or "none",
            # The creator, as a fact about the graph and not a name copied onto
            # the file: the step node id, the tool that ran, and the run it
            # belonged to. Empty for a file the run was handed, which is
            # correct -- nothing here created it.
            "createdByStep": creators[0] if creators else None,
            "createdByTool": (step.attrs.get("tool") if step else None),
            "runId": row.get("runId") or (step.attrs.get("runId") if step else None),
            "derivedFrom": sources,
            "supersedes": replaced,
            "preserved": bool(attrs.get("preserved")),
            "preserveSkipped": attrs.get("preserveSkipped") or "",
            "recoverable": _preserved_path(row) is not None,
        })
    return {"path": rel_path, "versions": out, "current": attest(project_id, rel_path)}


def restore(project_id: str, node_id: str, dest: Any) -> Path:
    """Write a recorded version's bytes back out. The recovery, not the record.

    Raises with the reason when it cannot, and the reasons are different
    problems: no such version, or a version whose bytes were never kept (over
    the size cap, or recorded before this registry existed). "It is gone" and
    "I never had it" are not the same apology.
    """
    # ponytail: linear scan of the project's file nodes. Recovery is an
    # interactive, rare call and a project holds tens to hundreds of them; add
    # a `node_id` filter to `store.run_graph_nodes` if that stops being true.
    for row in store.run_graph_nodes(project_id, FILE) + \
            store.run_graph_nodes(project_id, DATASET):
        if row["id"] != node_id:
            continue
        kept = _preserved_path(row)
        if kept is None:
            raise FileNotFoundError(
                f"{node_id} is recorded but its bytes were not preserved "
                f"({(row['attrs'] or {}).get('preserveSkipped') or 'no reason recorded'})")
        target = Path(dest)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(kept, target)
        return target
    raise FileNotFoundError(f"no recorded version {node_id} in {project_id}")


def cost_by_model(project_id: str) -> dict[str, dict[str, int]]:
    """Tokens and calls per model across the project.

    The analysis this codebase could not do at all until the two absent
    contract fields were recorded. Deliberately a plain rollup: a comparison
    that needs a paragraph to explain is not one a user will act on.
    """
    out: dict[str, dict[str, int]] = {}
    for row in store.run_graph_nodes(project_id, LLM_CALL):
        attrs = row.get("attrs") or {}
        name = str(attrs.get("model") or attrs.get("provider") or "unknown")
        bucket = out.setdefault(name, {"steps": 0, "costTokens": 0, "measured": 0})
        bucket["steps"] += 1
        bucket["costTokens"] += int(attrs.get("costTokens") or 0)
        bucket["measured"] += 1 if attrs.get("measured") else 0
    return out


if __name__ == "__main__":  # pragma: no cover - the runnable check
    # One self-check: a two-step run in an invented domain, replayed out of
    # SQLite, and the answer traced back to the request it came from.
    import tempfile, os

    os.environ.setdefault("LABRYNN_WORKSPACE", tempfile.mkdtemp())
    pid = "selfcheck-kiln"
    store.upsert_project(pid)
    record_request("r-1", pid, "which kiln firing wasted the most glaze")
    _record_step("r-1", pid, seq=0, tool="profile", args={}, ok=True,
                 error_class=None, duration_sec=0.1, produced=[],
                 grounding_kind="dataset_profile", scope="")

    class _R:
        answer = "firing 7"
        steps = [type("S", (), {"ok": True, "index": 0, "tool": "profile"})()]
        run_status = "complete"
        stopped_reason = "finished"
        state: dict = {}
        usage: dict = {}
        evidence_count = 1
        gate_refusals = 0
        gate = None
        stopped_detail = None

    record_result("r-1", pid, _R(), "which kiln firing wasted the most glaze")
    paths = trace_answer(pid, "r-1")
    assert paths, "the answer must be traceable back to the request"
    assert paths[0][0] == "request:r-1", paths
    assert store.get_run("r-1") is not None, "the run row must exist"

    # And the registry half: an output written twice keeps BOTH contents, and
    # the one that is no longer on disk still comes back.
    from app.config import settings
    from app.engines import workspace_tools as _wt

    proj = _wt.project_root(pid)
    (proj / "derived").mkdir(parents=True, exist_ok=True)
    (proj / "glaze.csv").write_text("firing,g\n7,41\n", encoding="utf-8")
    for content in ("firing,g\n7,41\n", "firing,g\n7,52\n"):  # equal length
        (proj / "derived" / "waste.csv").write_text(content, encoding="utf-8")
        _record_step("r-1", pid, seq=1, tool="transform_data",
                     args={"dataset_path": "glaze.csv"}, ok=True, error_class=None,
                     duration_sec=0.1, produced=["derived/waste.csv"],
                     grounding_kind=None, scope="")
    record = describe(pid, "derived/waste.csv")
    assert len(record["versions"]) == 2, record
    assert record["versions"][0]["type"] == CLEANED_DATA
    assert record["versions"][0]["typeBasis"] == "structural"
    assert record["current"]["verdict"] == REGISTERED
    back = restore(pid, record["versions"][0]["nodeId"],
                   Path(tempfile.mkdtemp()) / "recovered.csv")
    assert back.read_text(encoding="utf-8") == "firing,g\n7,41\n", "the lost version"
    print("ok:", paths[0], "| versions:", len(record["versions"]), "| recovered")
