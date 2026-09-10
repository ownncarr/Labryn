"""Workspace file tools — Labrynn's Read / Write / Edit / Glob.

Claude Code's leverage does not come from the model. It comes from the model
being able to read a file, change it, run something, see the real result, and
decide what to do next. Labrynn has the "run something" half already
(ExecutionSandbox) and none of the file half, so an agent could execute a script
but never author one, read its own output file, or fix a line it got wrong.

These are the missing tools, scoped to one project's workspace.

Containment
-----------
Every path is resolved and required to stay inside
``WORKSPACE_ROOT / <project_id>``. Checking a string prefix is not enough:
'../other-project/data.csv' resolves inside the root and would pass a prefix
test while crossing into another user's project. Resolution + ``relative_to`` is
the check that actually holds.

Nothing here is model-specific and nothing requires an LLM: the same tools are
callable by the deterministic loop, by a test, or by a model.
"""
from __future__ import annotations

import fnmatch
import logging
import os
import re
from pathlib import Path
from typing import Any, Optional

from app.config import settings

logger = logging.getLogger("labrynn.workspace_tools")

# Text the agent may read inline. Binary and data files are described, not dumped:
# pasting a 200MB CSV into context is how a run dies.
TEXT_SUFFIXES = {
    ".py", ".md", ".txt", ".json", ".jsonl", ".yaml", ".yml",
    ".csv", ".tsv", ".sql", ".log", ".ini", ".cfg", ".toml",
}

# Per-read ceiling. Large files are truncated with an explicit marker rather than
# silently cut — a silent truncation makes the agent reason about a file it only
# partly saw and never know it.
MAX_READ_BYTES = 200_000
MAX_LIST_ENTRIES = 500


class WorkspacePathError(ValueError):
    """A path escaped the project workspace, or names something unusable."""


#: A project id becomes a directory name. Anything that is not a single, plain
#: path segment is rejected BEFORE it is joined, because every containment check
#: downstream is anchored to the directory the id names — a traversing id moves
#: the anchor and the check then passes against the wrong root.
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def safe_project_id(project_id: str) -> str:
    """Return `project_id` if it can safely be one path segment, else raise."""
    pid = str(project_id or "").strip()
    if not _SAFE_ID.match(pid) or pid in (".", "..") or pid.startswith("."):
        raise WorkspacePathError(
            f"invalid project id {project_id!r}: must be a single alphanumeric segment"
        )
    return pid


def project_root(project_id: str, *, create: bool = True) -> Path:
    """The project's workspace directory, CREATING it by default.

    The default is right for the thirteen callers that are about to write a
    file. It is wrong for anything answering a question, and that mismatch has
    produced the same bug twice: `GET /api/workspace/{id}/files` and
    `GET /api/datasets/profile` each conjured a full directory skeleton for a
    project that does not exist, which is why this machine accumulated more
    workspace directories than it has project rows — and `delete_project` can
    never clean them up, because there is no row to delete them from.

    A READ path must pass `create=False`, or better, use
    :func:`project_root_if_exists` and handle the absent case honestly. Both
    endpoints above were fixed at the call site; this parameter is so the next
    one does not have to rediscover the trap.
    """
    root = (settings.WORKSPACE_ROOT / safe_project_id(project_id)).resolve()
    if create:
        root.mkdir(parents=True, exist_ok=True)
    return root


def project_root_if_exists(project_id: str) -> Optional[Path]:
    """The project's directory, or None when there isn't one. Never creates.

    "This workspace has no files yet" and "there is no such workspace" are two
    different answers, and a read endpoint that mkdirs its way out of the
    question can only ever give the first.
    """
    root = project_root(project_id, create=False)
    return root if root.is_dir() else None


def resolve_in_project(project_id: str, relative_path: str) -> Path:
    """Resolve `relative_path` and require it to stay inside the project.

    Absolute paths are rejected outright rather than silently reinterpreted:
    an agent passing /etc/passwd should get a clear error, not a confusing
    "file not found" for a path that was quietly rewritten.
    """
    if not relative_path or not str(relative_path).strip():
        raise WorkspacePathError("path is required")

    candidate = Path(str(relative_path))
    if candidate.is_absolute():
        # Allow an absolute path only if it is already inside this project —
        # profile_dataset hands back absolute paths, so refusing them outright
        # would make the tools inconsistent with each other.
        resolved = candidate.resolve()
        try:
            resolved.relative_to(project_root(project_id))
        except ValueError:
            raise WorkspacePathError(
                f"absolute path {relative_path!r} is outside this project's workspace; "
                "use a path relative to the workspace root"
            )
        return resolved

    resolved = (project_root(project_id) / candidate).resolve()
    try:
        resolved.relative_to(project_root(project_id))
    except ValueError:
        raise WorkspacePathError(
            f"path {relative_path!r} escapes the project workspace"
        )
    return resolved


def _rel(project_id: str, path: Path) -> str:
    try:
        return str(path.relative_to(project_root(project_id))).replace("\\", "/")
    except ValueError:
        return str(path)


# ---------------------------------------------------------------------------
# READ
# ---------------------------------------------------------------------------
def read_file(project_id: str, path: str, max_bytes: int = MAX_READ_BYTES) -> dict[str, Any]:
    """Read a workspace text file. Reports truncation rather than hiding it."""
    target = resolve_in_project(project_id, path)
    if not target.exists():
        raise FileNotFoundError(f"{_rel(project_id, target)} does not exist")
    if target.is_dir():
        raise WorkspacePathError(f"{_rel(project_id, target)} is a directory; use list_files")

    size = target.stat().st_size
    if target.suffix.lower() not in TEXT_SUFFIXES:
        # Describe rather than dump. An agent that needs the CONTENT of a binary
        # should run code over it, not paste it into its own context.
        return {
            "path": _rel(project_id, target),
            "readable_as_text": False,
            "size_bytes": size,
            "content": None,
            "note": (
                f"'{target.suffix}' is not read as text. Use sandbox_execute_python "
                "to open it programmatically."
            ),
        }

    with open(target, "r", encoding="utf-8", errors="replace") as fh:
        content = fh.read(max_bytes)
    truncated = size > max_bytes

    return {
        "path": _rel(project_id, target),
        "readable_as_text": True,
        "size_bytes": size,
        "truncated": truncated,
        "content": content + (
            f"\n\n... [TRUNCATED at {max_bytes} bytes of {size}]" if truncated else ""
        ),
        "line_count": content.count("\n") + 1,
    }


# ---------------------------------------------------------------------------
# WRITE
# ---------------------------------------------------------------------------
def write_file(project_id: str, path: str, content: str) -> dict[str, Any]:
    """Create or overwrite a workspace file.

    Writes atomically (temp + os.replace) so a crash mid-write leaves the
    previous version intact rather than a half-file the agent then reads back
    as truth.
    """
    target = resolve_in_project(project_id, path)
    target.parent.mkdir(parents=True, exist_ok=True)
    existed = target.exists()
    previous_size = target.stat().st_size if existed else 0

    tmp = target.with_suffix(target.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(content)
    os.replace(tmp, target)

    return {
        "path": _rel(project_id, target),
        "created": not existed,
        "overwritten": existed,
        "previous_size_bytes": previous_size,
        "size_bytes": target.stat().st_size,
        "line_count": content.count("\n") + 1,
    }


# ---------------------------------------------------------------------------
# EDIT
# ---------------------------------------------------------------------------
def edit_file(
    project_id: str, path: str, old_string: str, new_string: str, replace_all: bool = False
) -> dict[str, Any]:
    """Replace an exact string in a file.

    Refuses on 0 matches AND on >1 match unless replace_all — an ambiguous edit
    silently changing the wrong occurrence is worse than a failed edit, because
    the agent proceeds believing it fixed something it did not.
    """
    target = resolve_in_project(project_id, path)
    if not target.exists():
        raise FileNotFoundError(f"{_rel(project_id, target)} does not exist")

    original = target.read_text(encoding="utf-8", errors="replace")
    count = original.count(old_string)

    if count == 0:
        raise ValueError(
            f"old_string not found in {_rel(project_id, target)}. "
            "Read the file first and match its exact text, including indentation."
        )
    if count > 1 and not replace_all:
        raise ValueError(
            f"old_string appears {count} times in {_rel(project_id, target)}. "
            "Include more surrounding context to make it unique, or set replace_all=true."
        )

    updated = original.replace(old_string, new_string) if replace_all \
        else original.replace(old_string, new_string, 1)

    tmp = target.with_suffix(target.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(updated)
    os.replace(tmp, target)

    return {
        "path": _rel(project_id, target),
        "replacements": count if replace_all else 1,
        "size_bytes": target.stat().st_size,
    }


# ---------------------------------------------------------------------------
# LIST / GLOB
# ---------------------------------------------------------------------------
def list_files(project_id: str, pattern: str = "**/*") -> dict[str, Any]:
    """List workspace files matching a glob, newest first."""
    root = project_root(project_id)
    entries: list[dict[str, Any]] = []

    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel = _rel(project_id, p)
        # Match against the relative path so '*.csv' behaves as a user expects
        # rather than only matching top-level files.
        if pattern not in ("**/*", "*") and not (
            fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(p.name, pattern)
        ):
            continue
        try:
            stat = p.stat()
        except OSError:
            continue
        entries.append({
            "path": rel,
            "size_bytes": stat.st_size,
            "modified": stat.st_mtime,
            "readable_as_text": p.suffix.lower() in TEXT_SUFFIXES,
        })

    entries.sort(key=lambda e: e["modified"], reverse=True)
    truncated = len(entries) > MAX_LIST_ENTRIES
    return {
        "root": str(root),
        "pattern": pattern,
        "count": len(entries),
        "truncated": truncated,
        "files": entries[:MAX_LIST_ENTRIES],
    }


def workspace_tree(project_id: str, max_entries: int = 60) -> str:
    """A compact text view of the workspace, for putting in a prompt."""
    listing = list_files(project_id)
    files = listing["files"][:max_entries]
    if not files:
        return "(workspace is empty)"
    lines = [
        f"  {f['path']}  ({f['size_bytes']:,} bytes)"
        + ("" if f["readable_as_text"] else "  [binary/data]")
        for f in files
    ]
    if listing["count"] > len(files):
        lines.append(f"  ... and {listing['count'] - len(files)} more")
    return "\n".join(lines)
