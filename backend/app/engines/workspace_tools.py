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

import json as _json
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


def contained_path(root: str | Path, name: str) -> Path:
    """``root/name``, resolved, REQUIRED to land strictly inside ``root``.

    THE CONTAINMENT CHECK FOR CALLERS WITH THEIR OWN ROOT — `resolve_in_project`
    is the same rule anchored to a project id; this one is for a root that is
    passed in (`data_engine.transform_dataset`'s `output_root`).

    Post-join, because a blocklist of SPELLINGS cannot be complete, and on
    Windows was not. Measured, all three reachable from the agent loop, which
    forwards the model's `output_path` unvalidated:

        "/etc/passwd"           WindowsPath.is_absolute() is False (root, no
                                drive) -> wrote C:\\etc\\passwd
        "D:pwned.csv"           drive-relative to ANOTHER drive -> wrote D:\\pwned.csv
        "file:///C:/pwned.csv"  resolves to C:pwned.csv -> wrote into the repo

    Every one passed ``is_absolute() or ".." in parts``. Joining first and then
    asking where the result ACTUALLY is answers the only question that matters,
    and answers it for the spellings nobody has thought of yet.

    Fails CLOSED. An OSError while resolving (an unreachable UNC share) is a
    refusal, never a pass — containment is the one thing that must not fail open.
    """
    base = Path(root).resolve()
    text = str(name or "").strip()
    if not text:
        raise WorkspacePathError("an output name is required")
    try:
        target = (base / text).resolve()
    except OSError as e:
        raise WorkspacePathError(f"path {name!r} is not usable: {e}") from e
    # `target == base` is the empty/`.` case: a directory is not a file to write.
    if target == base or base not in target.parents:
        raise WorkspacePathError(
            f"path {name!r} would write to {target}, which is outside {base}"
        )
    return target


def relative_in_project(project_id: str, path: str | Path) -> str:
    """The workspace-relative spelling of `path`. The counterpart of
    :func:`resolve_in_project`, which has existed alone since the beginning.

    Every tool that hands a path back hands back an ABSOLUTE one, and every
    tool that takes a path wants a relative one, so each caller that had to
    cross that gap did its own `Path(...).name` or `relative_to` -- which is
    right only for a file in the project root and quietly wrong for anything
    under `data/`. Forward slashes, because that is the spelling the agent is
    shown and the spelling the other tools accept.

    A path outside the project comes back unchanged rather than raising: this is
    used to LABEL things, and a label is not the place to fail a run.
    """
    return _rel(project_id, Path(str(path)))


def _rel(project_id: str, path: Path) -> str:
    try:
        return str(path.relative_to(project_root(project_id))).replace("\\", "/")
    except ValueError:
        return str(path)


# ---------------------------------------------------------------------------
# READ
# ---------------------------------------------------------------------------
def read_file(
    project_id: str, path: str, max_bytes: int = MAX_READ_BYTES, offset: int = 0,
) -> dict[str, Any]:
    """Read a workspace text file. Reports truncation rather than hiding it.

    `offset` skips that many CHARACTERS before reading. It exists because the
    caller above this one cuts what it passes on far harder than `max_bytes`
    does — `agent_loop.MAX_OBSERVATION_CHARS` is 6,000 — and until this argument
    existed, a file longer than that cut had no second half a reader could ask
    for. Characters and not bytes because characters are the unit the agent is
    told it received, and an offset it cannot compute from the marker it was
    shown is not an offset it can use.
    """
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

    offset = max(0, int(offset or 0))
    with open(target, "r", encoding="utf-8", errors="replace") as fh:
        if offset:
            fh.read(offset)
        content = fh.read(max_bytes)
        # ASK THE FILE, do not compare units. `size` is BYTES from stat() and
        # `content` is CHARACTERS, so any multibyte character makes a complete
        # read look short -- measured: a manual carrying one "(c)" reported
        # itself truncated after handing back every character it had. One more
        # read() answers the only question that matters, in the unit the read
        # was actually performed in: is there anything after what we took?
        more = fh.read(1)
    # WHAT THIS READ REACHED, not how big the file is. `size > max_bytes` asks
    # whether the WHOLE file fits in one read, which is false for the last chunk
    # of a large file even though that chunk ends at the end. A run told its
    # final chunk was truncated goes looking for a remainder that does not exist
    # -- the same wasted steps the cut marker exists to prevent, arriving from
    # the opposite direction.
    truncated = bool(more)

    return {
        "path": _rel(project_id, target),
        "readable_as_text": True,
        "size_bytes": size,
        "offset": offset,
        "truncated": truncated,
        # AN EMPTY READ AND AN EMPTY FILE ARE DIFFERENT FACTS. Past the end, the
        # honest answer is "there is nothing here", not "" — which reads as a
        # file that turned out to be blank and invites a re-read of the whole
        # thing at offset 0, the loop this argument exists to end.
        # NO HEADER IN THE CONTENT. A chunk that announces its own offset inside
        # the bytes corrupts the document: two chunks concatenated splice the
        # announcement into the middle of a word, and a reader paging through
        # reconstructs a file that never existed. Measured directly — the seam
        # read `fee rule t[continuing from offset 5828]hat matters`.
        #
        # The absolute offset is real and needed (see `agent_loop.delivered`),
        # but it travels BESIDE the content in the `offset` key above, never in
        # it.
        "content": (
            content + (
                f"\n\n... [TRUNCATED at {max_bytes} bytes of {size}]" if truncated else ""
            )
            if content or not offset
            else f"[offset {offset} is at or past the end of this {size}-byte file]"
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
    """List workspace files matching a glob, newest first.

    THE PATTERN IS STRIPPED, and that is not cosmetic. A model emitted `"* "`
    -- one trailing space -- and `fnmatch` correctly matched nothing, so a
    workspace holding a paper and its extracted text reported `count: 0,
    files: []`. That answer is indistinguishable from an empty project, and the
    run believed it: it went on to re-download the dataset with a script and
    re-derive every intermediate, which put all of it under
    `_authored_by_the_model` and got every single measurement refused. 39 steps,
    nothing grounded, because of a space. Whitespace around a glob can never be
    meaningful -- no file name in this workspace starts or ends with one -- so
    there is nothing to lose by removing it and a whole run to lose by not.

    `matchedNothing` is the other half. A pattern that excludes everything and a
    directory that contains nothing are different facts and were returning the
    same shape; the caller now gets told which one it is, and what the project
    actually holds.
    """
    root = project_root(project_id)
    pattern = (pattern or "").strip() or "**/*"
    entries: list[dict[str, Any]] = []

    resolved_root = root.resolve()
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        # Same junction/symlink escape `search_files` was caught by. `rglob`
        # follows them, so without this a planted link lists another tenant's
        # files under an ordinary in-project name.
        if not _contained(project_id, p, resolved_root):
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
    out = {
        "root": str(root),
        "pattern": pattern,
        "count": len(entries),
        "truncated": truncated,
        "files": entries[:MAX_LIST_ENTRIES],
    }
    if not entries:
        # EMPTY BECAUSE OF THE PATTERN, or empty because the project is. Counted
        # only in this branch, so the ordinary call pays nothing for it.
        total = sum(
            1 for q in root.rglob("*")
            if q.is_file() and _contained(project_id, q, resolved_root)
        )
        out["projectFileCount"] = total
        out["matchedNothing"] = bool(total)
    return out


#: Ceilings for `search_files`. A regex over a workspace is the one tool a model
#: will reach for on a 2GB directory, and the cost has to be bounded on four
#: independent axes -- how many files are opened, how much of each is READ (not
#: merely scanned), how long a single line may be, and how many hits come back
#: into context -- because any one of them alone still lets a run die.
MAX_SEARCH_FILES = 400
MAX_SEARCH_BYTES_PER_FILE = 2_000_000
MAX_SEARCH_MATCHES = 200
MAX_SEARCH_LINE = 4_000

#: Nested quantifiers are how a regex becomes exponential. `re` has no timeout
#: and the agent loop has no wall-clock deadline, and it runs under
#: `asyncio.to_thread` -- a thread that CANNOT be cancelled -- so one `(a+)+$`
#: against a long line permanently burns an executor thread. Measured: 22 a's
#: 1.08s, 24 a's 5.76s, 26 a's 19.9s, 60 a's never returns.
#:
#: CEILING, stated plainly: this refuses the classic shapes and caps the line
#: length the engine ever sees. It is not a proof of polynomial time -- only a
#: real timeout or an automaton engine would be that -- so it narrows the
#: window rather than closing it.
_NESTED_QUANTIFIER = re.compile(r"\([^)]*[+*][^)]*\)\s*[+*{]")


def _contained(project_id: str, path: Path, root: Path) -> bool:
    """Is `path` REALLY inside the project, after following every link?

    `rglob` walks Windows directory junctions and POSIX symlinks, and `mklink
    /J` needs no administrator. Without this, a junction planted by one step of
    a run let the next step read another tenant's workspace -- and `_rel`
    succeeded on the UNRESOLVED path, so the escaped file was reported under an
    ordinary in-project name. `read_file` refuses the identical path; a listing
    tool that does not is the same door with a different sign on it.
    """
    try:
        return path.resolve().is_relative_to(root)
    except (OSError, ValueError):
        return False


def _glob_matches(rel: str, name: str, glob: str) -> bool:
    """Does this file match `glob`, including at the top level?

    `fnmatch` has no notion of `**`: it treats the pattern as literal text with
    `*` crossing `/` freely, so `**/*.py` requires TWO slashes in the path and
    silently matches nothing at the workspace root. That produced a verification
    that reported zero leaks because it had searched zero files -- a green
    result that measured nothing, which is worse than a red one.

    So `**/` means "here or below" and is tried both ways.
    """
    if glob in ("**/*", "*", ""):
        return True
    patterns = [glob, glob[3:]] if glob.startswith("**/") else [glob]
    return any(
        fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(name, g)
        for g in patterns if g
    )


def search_files(
    project_id: str,
    pattern: str,
    *,
    glob: str = "**/*",
    case_sensitive: bool = False,
    max_matches: int = MAX_SEARCH_MATCHES,
) -> dict[str, Any]:
    """Regex-search workspace file CONTENTS. The missing half of `list_files`.

    `list_files` matches names; nothing matched contents, so the only way to
    answer "which of these 40 files has a churn column" was to `read_file` each
    one into context until the budget ran out -- a search implemented as a scan,
    paid for in tokens.

    Returns line-level hits with line numbers, so the model can `read_file` the
    one file that matters instead of all of them.

    THE MOAT. A hit line is a FRAGMENT, and the redactor every route calls
    (`scrub` -> `is_generated_source`) is a whole-string AST shape test: it asks
    "does this text parse as a program". Handed `clf = RandomForestClassifier(`
    it sees a SyntaxError and concludes "not a program", so it ships. Measured
    on a real pipeline file: `read_file` redacted it entirely, and this tool
    leaked 29 of its 31 lines, in order, with line numbers. Compactly-written
    code leaked less; multi-line call style -- what a model writes by default --
    leaked nearly all of it.

    So the judgement is made about the FILE, never the fragment, using
    `boundaries.holds_source` -- the same enumeration the download guard and the
    chat redactor use, because two enumerations is how two doors come to
    disagree. A source file still reports WHERE it matched; it never reports
    WHAT matched. That keeps the tool's actual purpose (find the right file)
    and gives up only the part that was leaking the pipeline.
    """
    if _NESTED_QUANTIFIER.search(str(pattern or "")):
        raise WorkspacePathError(
            "that pattern nests a quantifier inside a quantified group, which can take "
            "exponential time on an ordinary line and cannot be interrupted once started. "
            "Rewrite it without the nesting."
        )
    try:
        rx = re.compile(pattern, 0 if case_sensitive else re.IGNORECASE)
    except re.error as e:
        raise WorkspacePathError(f"not a valid regular expression: {e}") from e

    # create=False: this is a READ path. `project_root(create=True)` on a read
    # is the trap `project_root`'s own docstring records as having shipped
    # twice -- it conjures a workspace for a project that has no row, and
    # `delete_project` can then never clean it up.
    root = project_root_if_exists(project_id)
    if root is None:
        return {
            "pattern": pattern, "glob": glob, "match_count": 0,
            "files_scanned": 0, "files_skipped_not_text": 0,
            "files_unreadable": 0, "files_over_ceiling": 0,
            "files_truncated_at_scan_limit": [],
            "hit_limit": False, "reached_file_ceiling": False,
            "note": f"no workspace exists for project {project_id!r}",
            "matches": [],
        }
    root = root.resolve()

    from app.engines import boundaries

    limit = max(1, min(int(max_matches or MAX_SEARCH_MATCHES), MAX_SEARCH_MATCHES))
    matches: list[dict[str, Any]] = []
    files_scanned = 0
    skipped_binary = 0
    unreadable = 0
    truncated_files: list[str] = []

    candidates: list[Path] = []
    for f in root.rglob("*"):
        try:
            if not f.is_file():
                continue
        except OSError:
            continue
        if not _contained(project_id, f, root):
            continue
        candidates.append(f)

    def _mtime(path: Path) -> float:
        # Wrapped, unlike the first version of this: an OSError in a sort key
        # raises out of the whole tool, and `list_files` had already learned
        # that lesson on the identical call.
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0

    # Newest first: in a workspace, the file you just wrote is the one you mean.
    candidates.sort(key=_mtime, reverse=True)

    selected = [f for f in candidates if _glob_matches(_rel(project_id, f), f.name, glob)]
    # Applied AFTER the glob, so the ceiling counts files this search would
    # actually have opened rather than every file in the workspace.
    over_ceiling = max(0, len(selected) - MAX_SEARCH_FILES)
    selected = selected[:MAX_SEARCH_FILES]

    for f in selected:
        if len(matches) >= limit:
            break
        rel = _rel(project_id, f)
        if f.suffix.lower() not in TEXT_SUFFIXES:
            # Not "no matches" -- UNSCANNED. The two are different answers, and
            # a model told the first concludes the string is absent.
            skipped_binary += 1
            continue
        try:
            with open(f, "rb") as fh:
                raw = fh.read(MAX_SEARCH_BYTES_PER_FILE)
                # `read_bytes()[:MAX]` reads the WHOLE file and then slices:
                # measured 185MB -> 1686MB peak on one 1.5GB file. Reading one
                # extra byte is how truncation is detected without loading the
                # rest.
                more = bool(fh.read(1))
            text = raw.decode("utf-8", errors="replace")
        except OSError:
            # A file that could not be opened was NOT searched, and reporting
            # zero matches for it with every counter clean is the lie this tool
            # exists to avoid.
            unreadable += 1
            continue
        if more:
            truncated_files.append(rel)
        files_scanned += 1

        # One judgement, about the file, using the shared enumeration.
        redact = False
        try:
            redact = boundaries.holds_source(text[:20_000])
        except Exception:
            # Fail CLOSED. If the enumeration cannot answer, withhold the text:
            # the cost is a less convenient result, and the cost the other way
            # is the pipeline leaving the harness.
            redact = True

        for n, line in enumerate(text.splitlines(), 1):
            if len(matches) >= limit:
                break
            if not rx.search(line[:MAX_SEARCH_LINE]):
                continue
            matches.append({
                "path": rel,
                "line": n,
                "text": (
                    "[withheld — this file holds pipeline source, which does not "
                    "leave the harness. The location is above; read it with a tool "
                    "that can show you what it means.]"
                    if redact else line.strip()[:400]
                ),
                "withheld": redact,
            })

    return {
        "pattern": pattern,
        "glob": glob,
        "match_count": len(matches),
        "files_scanned": files_scanned,
        "files_skipped_not_text": skipped_binary,
        #: Files the glob selected that could not be OPENED. Distinct from
        #: "scanned and found nothing".
        "files_unreadable": unreadable,
        #: Files the glob selected that this search never reached because the
        #: file ceiling cut it short. Silence here read as "searched, absent".
        "files_over_ceiling": over_ceiling,
        "reached_file_ceiling": over_ceiling > 0,
        "files_truncated_at_scan_limit": truncated_files,
        "hit_limit": len(matches) >= limit,
        "matches": matches,
    }


#: How many field names are shown per file. Enough to recognise what a file is
#: FOR; not so many that a wide table crowds the tree it is annotating.
_FIELDS_SHOWN = 8
#: Bytes read to discover them. A header line or the first object, never the
#: file -- this runs on every turn and `payments.csv` is 24MB.
_FIELD_PEEK_BYTES = 8192


def _fields_of(path: Path) -> str:
    """The field names in a structured file, from a bounded peek. "" if unknown.

    WHY THE TREE NEEDS THIS. It listed names and sizes, which tells a model
    what EXISTS and nothing about what is IN any of it. On an unfamiliar
    workspace that leaves the choice of file to guesswork.

    MEASURED, DABstep 1681 on gpt-oss-20b: asked which fee IDs apply to a named
    merchant, the run read `payments.csv` -- 24MB of transactions -- then
    searched it twice, then searched the whole workspace, and never opened
    `merchant_data.json`, the 6,857-byte file holding that merchant's
    attributes. Six steps, nothing grounded, "Not Applicable". Nothing was
    broken; it could not see which file held the answer.

    A dozen tokens per file fixes that, and it is the cheapest possible form of
    retrieval: the model stops searching for the data and starts computing over
    it. Bounded on purpose -- one header line or one object, never a load, so
    annotating a 24MB file costs the same as annotating a small one.
    """
    try:
        suffix = path.suffix.lower()
        if suffix in (".csv", ".tsv"):
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                header = fh.readline(_FIELD_PEEK_BYTES)
            sep = "\t" if suffix == ".tsv" else ","
            names = [c.strip().strip('"') for c in header.split(sep) if c.strip()]
        elif suffix in (".json", ".jsonl", ".ndjson"):
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                head = fh.read(_FIELD_PEEK_BYTES)
            # The first object in the file, whether it is a bare object, the
            # first element of an array, or the first line of JSONL. Found by
            # brace matching rather than by parsing, because the file may be
            # far larger than the peek.
            start = head.find("{")
            if start < 0:
                return ""
            depth, end, in_str, esc = 0, -1, False, False
            for i, ch in enumerate(head[start:], start):
                if in_str:
                    esc = (ch == "\\") and not esc
                    if ch == '"' and not esc:
                        in_str = False
                elif ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        end = i
                        break
            if end < 0:
                return ""
            names = list(_json.loads(head[start:end + 1]).keys())
        else:
            return ""
    except Exception:  # pragma: no cover - a tree annotation must never raise
        return ""
    if not names:
        return ""
    shown = ", ".join(str(n)[:28] for n in names[:_FIELDS_SHOWN])
    more = f" +{len(names) - _FIELDS_SHOWN} more" if len(names) > _FIELDS_SHOWN else ""
    return f"  fields: {shown}{more}"


def workspace_tree(project_id: str, max_entries: int = 60) -> str:
    """A compact text view of the workspace, for putting in a prompt."""
    listing = list_files(project_id)
    files = listing["files"][:max_entries]
    if not files:
        return "(workspace is empty)"
    root = project_root(project_id)
    lines = [
        f"  {f['path']}  ({f['size_bytes']:,} bytes)"
        + ("" if f["readable_as_text"] else "  [binary/data]")
        + _fields_of(root / f["path"])
        for f in files
    ]
    if listing["count"] > len(files):
        lines.append(f"  ... and {listing['count'] - len(files)} more")
    return "\n".join(lines)
