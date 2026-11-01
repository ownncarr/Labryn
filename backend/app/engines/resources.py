"""What an investigation LEFT BEHIND, as things you can point at.

An investigation is a conversation that produces resources: a dataset it
wrote, a model it trained, a pipeline it saved. Until now none of those was a
first-class object. A dataset was a path, a model was a row you could not
score with, and a pipeline was a step list bound to one file — so there was
nothing for the user to reference in a later conversation, and nothing for a
home screen to list.

This is the index. It derives from the existing stores and adds no table.

THE ONE JUDGEMENT IT MAKES is whether Labrynn produced a dataset or the user
put it there, and it makes it from recorded facts rather than from a filename
convention:

  written   a step of a recorded run named this file as its output --
            `write_file` stores the path it was given, and `data_transform`
            returns `outputPath`, which lands in the step's stdout.
  fetched   `acquire` wrote a provenance entry for it, with the URL, the
            licence the publisher declared, and when we looked.
  uploaded  neither. The user put it here, which is itself the answer to
            "where did this come from".

A file whose record cannot be read falls back to `uploaded`. That
under-claims, and under-claiming is the right direction: the alternative is
telling a researcher that Labrynn produced a file it merely found on disk.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

from app import store
from app.engines import workspace_tools as wt

logger = logging.getLogger(__name__)

KIND_DATASET = "dataset"
KIND_MODEL = "model"
KIND_PIPELINE = "pipeline"
#: The kinds a reference can name. Ordered as the pickers list them.
KINDS: tuple[str, ...] = (KIND_DATASET, KIND_MODEL, KIND_PIPELINE)

ORIGIN_WRITTEN = "written"
ORIGIN_FETCHED = "fetched"
ORIGIN_UPLOADED = "uploaded"

#: "Labrynn produced this." Fetching is producing: the user did not put the
#: file there, Labrynn went and got it, and the provenance record says from
#: where. Uploading is the one case where the answer is "you did".
PRODUCED: frozenset[str] = frozenset({ORIGIN_WRITTEN, ORIGIN_FETCHED})

#: Result keys that name a file a capability chose itself. `data_transform`
#: picks the output name when the caller omits `output_path`, and reports it as
#: `outputPath` — which is the only record of the commonest call.
WRITE_RESULT_KEYS: tuple[str, ...] = ("outputPath",)

#: What counts as a dataset. Deliberately NOT every file a run writes: the one
#: `write_file` step in this install wrote `reports/worklog.md`, and a report is
#: not a dataset. Mirrors `sources.MENTIONABLE_SUFFIXES`, and
#: `test_resources.py` fails if the two drift.
DATA_SUFFIXES: tuple[str, ...] = (".csv", ".tsv", ".data", ".json", ".jsonl", ".parquet")

#: Directories under a workspace holding LABRYNN'S OWN BOOKKEEPING rather than
#: the user's data, skipped by the scan. `runs/` is `run_log`'s -- 163 `.json` /
#: `.jsonl` files in this install, every one of which the suffix filter above
#: would otherwise call a dataset -- and `models/` is `artifact_engine`'s. A
#: short enumeration, because the alternative is a rule about file CONTENT that
#: would eventually disagree with the modules that write these.
SKIP_DIRS: frozenset[str] = frozenset({"runs", "models"})

#: Files one workspace scan will look at. A ceiling, not a page: this is read by
#: a home screen, and a workspace holding 3,000 files must not turn that into a
#: walk of the whole tree.
MAX_SCAN_FILES = 2_000


@dataclass(frozen=True)
class Resource:
    """One thing a later conversation can point at."""

    kind: str
    #: What a reference RESOLVES TO. Workspace-relative for a dataset, because
    #: that is what every tool takes; the stored id for a model or a pipeline.
    #: Never an absolute path — those are refused everywhere else in the
    #: product and would be the one way to smuggle one to the client.
    ref: str
    name: str
    projectId: str
    projectName: str = ""
    createdAt: str = ""
    #: Datasets only. Empty for kinds where the question does not arise: a
    #: model row exists because Labrynn trained it.
    origin: str = ""
    #: The run that produced it, when one is recorded. Empty is "not recorded",
    #: never "none".
    producedByRunId: str = ""
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def produced(self) -> bool:
        return self.kind != KIND_DATASET or self.origin in PRODUCED

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "ref": self.ref,
            "name": self.name,
            "projectId": self.projectId,
            "projectName": self.projectName,
            "createdAt": self.createdAt,
            "origin": self.origin,
            "originKnown": bool(self.origin),
            "producedByRunId": self.producedByRunId,
            "produced": self.produced,
            "detail": self.detail,
        }


# ---------------------------------------------------------------------------
# Datasets
# ---------------------------------------------------------------------------
def _paths_from_write_file(args: dict[str, Any], _payload: dict[str, Any]) -> list[str]:
    """The path the tool was given. Always present, always the file written."""
    return [str(args.get("path") or "")]


def _paths_from_transform(args: dict[str, Any], payload: dict[str, Any]) -> list[str]:
    """`output_path` when the caller named one, and the RESULT either way.

    `output_path` is optional; when it is omitted the engine picks the name and
    reports it as `outputPath`, which is the only record of the commonest
    call.
    """
    out = [str(args.get("output_path") or "")]
    for block in _json_objects(payload.get("stdout")):
        out.append(str(block.get("outputPath") or ""))
    return out


#: How each tool names the file it wrote. ONE enumeration: `WRITE_TOOLS` is its
#: keys, and `store.steps_that_wrote_data` builds its narrowing SQL from that,
#: so a tool added here reaches the classifier rather than being filtered out
#: before it arrives.
#:
#: `edit_file` is absent deliberately, not by oversight — it only changes a
#: file that already exists, so it never introduces a dataset.
_EXTRACTORS: dict[str, Any] = {
    "write_file": _paths_from_write_file,
    "transform_data": _paths_from_transform,
}

WRITE_TOOLS: tuple[str, ...] = tuple(_EXTRACTORS)


def _norm(project_id: str, raw: str) -> str:
    """The workspace-relative, forward-slash spelling of a recorded path.

    A step records its write two ways -- `write_file`'s `path` and a named
    `output_path` are already workspace-relative, `data_transform`'s reported
    `outputPath` is ABSOLUTE -- and both have to end up spelled the way the
    directory scan spells what it finds, or comparing them means nothing.
    """
    text = str(raw or "").strip().replace("\\", "/")
    if not text:
        return ""
    from pathlib import Path as _P

    if _P(text).is_absolute():
        text = wt.relative_in_project(project_id, text).replace("\\", "/")
    return text.strip("/")


def _scan(root) -> list[tuple[str, Any]]:
    """Every data file in one workspace as (relative path, Path), newest first.

    RECURSIVE, and that is the fix. It used to scan `<project>/data` only, one
    level deep, and ref everything as `data/{name}` -- so once `output_root` made
    a relative `output_path` resolve against the WORKSPACE ROOT, the commonest
    call's output (and the no-`output_path` default) landed outside `data/` and
    was invisible to the resource list. Measured: after four registry calls the
    workspace held `out.csv` and `reading__transformed.csv` at its root and
    `datasets()` saw neither.
    """
    out: list[tuple[str, Any]] = []
    stack = [root]
    while stack and len(out) < MAX_SCAN_FILES:
        try:
            entries = sorted(stack.pop().iterdir())
        except OSError:
            continue
        for p in entries:
            if p.name.startswith("."):
                continue
            if p.is_dir():
                if p.name not in SKIP_DIRS:
                    stack.append(p)
                continue
            if not p.name.lower().endswith(DATA_SUFFIXES):
                continue
            out.append((p.relative_to(root).as_posix(), p))
            if len(out) >= MAX_SCAN_FILES:
                break
    out.sort(key=lambda pair: _mtime(pair[1]), reverse=True)
    return out


def _mtime(path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _written(project_ids: Optional[list[str]] = None) -> dict[tuple[str, str], str]:
    """`(projectId, relative path) -> runId`, for every file a run recorded writing.

    KEYED ON THE PATH, NOT THE BASENAME. The basename was the key until one
    `transform_data` call was measured leaving TWO same-named files holding
    DIFFERENT NUMBERS -- the run's answer at `<root>/rules__transformed.csv` and
    `sensitivity`'s alternative-reading probe at
    `<root>/data/rules__transformed.csv`. On a basename key the PROBE's byproduct
    was the file stamped origin='written', producedByRunId=<run>, and the run's
    real output was not listed at all: a figure attributed to a computation the
    run did not choose. The probe no longer persists at all
    (`data_engine.transform_dataset(persist=False)`); this key is why a future
    one cannot inherit a run's name either.

    Dispatch is on the TOOL and on nothing else, which is load-bearing twice
    over. A stored step's `args` carries every property of the action schema
    regardless of which tool ran, so `args["path"]` is populated on steps that
    wrote nothing at all. And the store's narrowing is a substring match, so a
    step whose thought merely mentions `write_file`, or whose stdout happens to
    contain `outputPath`, arrives here too. Keying off either would classify
    files the run only looked at as files Labrynn produced.
    """
    out: dict[tuple[str, str], str] = {}
    for row in store.steps_that_wrote_data(
        project_ids, tools=WRITE_TOOLS, result_keys=WRITE_RESULT_KEYS
    ):
        payload = row["payload"]
        pid = row["projectId"]
        run_id = str(row.get("runId") or "")
        action = payload.get("agentAction") or {}
        extract = _EXTRACTORS.get(str(action.get("tool") or ""))
        if extract is None:
            continue

        for raw in extract(action.get("args") or {}, payload):
            # No suffix filter — this is consulted for names that already passed
            # the scan's own filter, and a second copy of that rule could not
            # change an outcome. Mutation testing proved it by deleting it with
            # the suite still green.
            rel = _norm(pid, raw)
            if rel:
                out[(pid, rel)] = run_id
    return out


def _json_objects(text: Any) -> Iterable[dict[str, Any]]:
    """Top-level JSON objects in a step's stdout, best effort.

    A step's stdout is a tool result dumped with `json.dumps`, sometimes
    truncated at `MAX_OBSERVATION_CHARS`. A truncated one will not parse and
    yields nothing, which costs the file its `written` classification and
    claims nothing false.
    """
    import json

    raw = str(text or "").strip()
    if not raw.startswith("{"):
        return []
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        return []
    return [parsed] if isinstance(parsed, dict) else []


def _fetched(project_id: str) -> dict[str, dict[str, Any]]:
    """The provenance `acquire` recorded, or `{}` when it recorded none."""
    try:
        from app.engines.acquire import provenance_for

        return provenance_for(project_id) or {}
    except Exception:  # pragma: no cover - a missing record is not an error
        logger.debug("no provenance readable for %r", project_id, exc_info=True)
        return {}


def datasets(
    project_id: Optional[str] = None,
    *,
    produced_only: bool = True,
) -> list[Resource]:
    """Datasets in one workspace, or in all of them.

    `produced_only` is the default because that is the question the home
    screen asks. It is a filter and not a different derivation: the origin is
    computed the same way either way, so a caller that wants the uploads gets
    them labelled rather than guessed at.
    """
    projects = (
        [{"id": project_id, "name": ""}]
        if project_id
        else store.list_projects()
    )
    names = {str(p.get("id")): str(p.get("name") or "") for p in projects}
    ids = list(names)
    written = _written(ids)

    out: list[Resource] = []
    for pid in ids:
        try:
            root = wt.project_root(pid, create=False)
        except wt.WorkspacePathError:
            continue
        if not root.is_dir():
            continue

        found = _scan(root)
        # The basename stays usable as a FALLBACK key, for the records written
        # before paths were the key -- but only where it is UNAMBIGUOUS in this
        # workspace. Two files sharing one basename is exactly the situation that
        # let a probe's byproduct be stamped as a run's output, so where it
        # recurs the fallback declines to guess and the file reads as an upload.
        by_base: dict[str, int] = {}
        for rel, _p in found:
            base = rel.rsplit("/", 1)[-1]
            by_base[base] = by_base.get(base, 0) + 1

        fetched = _fetched(pid)
        for rel, path in found:
            name = path.name
            run_id = written.get((pid, rel), "")
            if not run_id and by_base.get(name) == 1:
                run_id = written.get((pid, name), "")
            prov = fetched.get(name) or {}
            if run_id:
                origin = ORIGIN_WRITTEN
            elif prov.get("url"):
                origin = ORIGIN_FETCHED
            else:
                origin = ORIGIN_UPLOADED

            if produced_only and origin not in PRODUCED:
                continue

            try:
                size = path.stat().st_size
                when = _iso(path.stat().st_mtime)
            except OSError:
                size, when = 0, ""

            out.append(Resource(
                kind=KIND_DATASET,
                ref=rel,
                name=name,
                projectId=pid,
                projectName=names.get(pid, ""),
                createdAt=when,
                origin=origin,
                producedByRunId=run_id,
                detail={
                    "sizeBytes": size,
                    # The publisher's own words, verbatim, or absent. Never
                    # "free to use" by default.
                    "url": str(prov.get("url") or ""),
                    "licence": str(prov.get("licence") or ""),
                    "fetchedAt": str(prov.get("fetchedAt") or ""),
                },
            ))
    return out


def _iso(mtime: float) -> str:
    import datetime

    return datetime.datetime.fromtimestamp(
        mtime, datetime.timezone.utc
    ).isoformat()


# ---------------------------------------------------------------------------
# Models and pipelines
# ---------------------------------------------------------------------------
def models(project_id: Optional[str] = None, *, limit: int = 200) -> list[Resource]:
    """Every model Labrynn trained. No origin question arises: the row exists
    because a run trained it."""
    rows = (
        store.project_models(project_id)
        if project_id
        else store.all_models(limit=limit)
    )
    out: list[Resource] = []
    for row in rows:
        payload = row if "algorithm" in row else (row.get("payload") or row)
        mid = str(row.get("id") or payload.get("id") or "")
        if not mid:
            continue
        out.append(Resource(
            kind=KIND_MODEL,
            ref=mid,
            name=str(payload.get("name") or payload.get("algorithm") or mid),
            projectId=str(row.get("project_id") or row.get("projectId") or ""),
            projectName=str(row.get("projectName") or ""),
            createdAt=str(row.get("created_at") or row.get("createdAt") or ""),
            producedByRunId=str(row.get("run_id") or row.get("runId") or ""),
            detail={
                "algorithm": str(payload.get("algorithm") or ""),
                "targetColumn": str(payload.get("targetColumn") or ""),
                "metricName": str(payload.get("metricName") or ""),
                "metricScore": payload.get("metricScore"),
                # The exact predicate for "can this score new data". 21 live
                # rows are False WITH a real score, so it says nothing about
                # whether a score exists.
                "scoreable": bool(payload.get("scoreable")),
                "status": str(payload.get("status") or ""),
            },
        ))
    return out


def pipelines(project_id: Optional[str] = None, *, limit: int = 200) -> list[Resource]:
    rows = (
        store.list_pipelines(project_id)
        if project_id
        else store.all_pipelines(limit=limit)
    )
    out: list[Resource] = []
    for row in rows:
        pid = str(row.get("pipeline_id") or row.get("pipelineId") or "")
        if not pid:
            continue
        steps = row.get("steps") or []
        out.append(Resource(
            kind=KIND_PIPELINE,
            ref=pid,
            name=str(row.get("name") or pid),
            projectId=str(row.get("project_id") or row.get("projectId") or ""),
            projectName=str(row.get("projectName") or ""),
            createdAt=str(row.get("created_at") or row.get("createdAt") or ""),
            detail={
                "version": row.get("version"),
                "stepCount": len(steps) if isinstance(steps, list) else 0,
            },
        ))
    return out


def index(
    kinds: Optional[Iterable[str]] = None,
    *,
    project_id: Optional[str] = None,
    produced_only: bool = True,
    limit: int = 200,
) -> list[Resource]:
    """The whole index, or the kinds asked for.

    Unknown kinds are IGNORED rather than raising: this is read by a picker,
    and a client from a later build asking for a kind this one does not have
    should get the kinds it does, not a 400 that empties the list.
    """
    wanted = [k for k in (list(kinds) if kinds else list(KINDS)) if k in KINDS]
    out: list[Resource] = []
    if KIND_DATASET in wanted:
        out.extend(datasets(project_id, produced_only=produced_only))
    if KIND_MODEL in wanted:
        out.extend(models(project_id, limit=limit))
    if KIND_PIPELINE in wanted:
        out.extend(pipelines(project_id, limit=limit))
    return out


def resolve(kind: str, ref: str, project_id: Optional[str] = None) -> Optional[Resource]:
    """The resource a reference names, or None.

    None is the whole point: a reference the user could not have is a
    reference that resolves to nothing, and the caller then has no id to act
    on. Scanning the index rather than trusting the ref means a crafted one
    cannot reach a workspace the caller does not own — the same reason
    `resolve_in_project` exists for paths.
    """
    ref = (ref or "").strip()
    if not ref or kind not in KINDS:
        return None
    for r in index([kind], project_id=project_id, produced_only=False):
        if r.ref == ref:
            return r
    return None


# ---------------------------------------------------------------------------
# References carried by a turn
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ResolvedRefs:
    """What the user pointed at this turn, and what could not be found.

    `missing` is not an error path, it is a REPORTED result — the same rule
    `sources.ResolvedMentions` follows. An answer about a different resource
    would read as an answer about the one they named, so a reference that
    resolves to nothing has to reach the reply as a sentence rather than
    vanish.
    """

    found: tuple[Resource, ...] = ()
    missing: tuple[tuple[str, str], ...] = ()

    @property
    def any_referenced(self) -> bool:
        return bool(self.found or self.missing)

    def as_dict(self) -> dict[str, Any]:
        return {
            "found": [r.as_dict() for r in self.found],
            "missing": [{"kind": k, "ref": v} for k, v in self.missing],
        }

    def as_prompt_block(self) -> Optional[str]:
        """What the turn may act on, named exactly.

        The `ref` is included for datasets because it is the path a tool takes,
        and for models and pipelines because it is the id a capability takes.
        Without it the model has a name and no handle, which is how "run that
        model" became a sentence nobody could execute.
        """
        if not self.any_referenced:
            return None
        lines = ["RESOURCES THE USER POINTED AT THIS TURN"]
        for r in self.found:
            bits = [f"- {r.kind} {r.name} — reference it as {r.ref}"]
            if r.kind == KIND_DATASET and r.origin:
                bits.append(f"({r.origin})")
            if r.kind == KIND_MODEL:
                target = r.detail.get("targetColumn") or ""
                if target:
                    bits.append(f"(predicts {target})")
                if not r.detail.get("scoreable"):
                    # The exact predicate for "can this score new data". Saying
                    # so here is what stops a reply promising a prediction the
                    # artefact cannot make.
                    bits.append("(no kept artefact — it cannot score new data)")
            lines.append(" ".join(bits))
        for kind, ref in self.missing:
            lines.append(
                f"- {kind} {ref} — NOT FOUND in the workspaces you can read. Say so; "
                f"do not answer about a different one."
            )
        return "\n".join(lines)


def resolve_many(
    refs: Iterable[dict[str, Any]],
    project_id: Optional[str] = None,
    *,
    limit: int = 12,
) -> ResolvedRefs:
    """Resolve the references a turn carried.

    Bounded, because this is user input and each resolution scans an index.
    Duplicates collapse: pointing at the same thing twice is one reference.
    """
    found: list[Resource] = []
    missing: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for raw in list(refs or [])[:limit]:
        if not isinstance(raw, dict):
            continue
        kind = str(raw.get("kind") or "").strip()
        ref = str(raw.get("ref") or "").strip()
        if not kind or not ref or (kind, ref) in seen:
            continue
        seen.add((kind, ref))
        hit = resolve(kind, ref, project_id)
        if hit:
            found.append(hit)
        else:
            missing.append((kind, ref))
    return ResolvedRefs(tuple(found), tuple(missing))
