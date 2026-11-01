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
import difflib
import logging
import os
import re
from pathlib import Path, PureWindowsPath
from typing import Any, Optional

from app.config import settings
from app.engines.extract import TEXT_SUFFIXES as DOCUMENT_TEXT_SUFFIXES

logger = logging.getLogger("labrynn.workspace_tools")

# Text the agent may read inline. Binary and data files are described, not dumped:
# pasting a 200MB CSV into context is how a run dies.
TEXT_SUFFIXES = {
    ".py", ".md", ".txt", ".json", ".jsonl", ".yaml", ".yml",
    ".csv", ".tsv", ".sql", ".log", ".ini", ".cfg", ".toml",
} | set(DOCUMENT_TEXT_SUFFIXES)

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

    THE CONTAINMENT CHECK FOR A CALLER WITH ITS OWN ROOT — `resolve_in_project`
    is the same rule anchored to a project id; this one is for a root passed in
    (`data_engine.transform_dataset`'s `output_root`).

    POST-JOIN, because a blocklist of SPELLINGS cannot be complete, and on
    Windows was not. Measured, all three reachable from the agent loop, which
    forwards the model's `output_path` unvalidated, past a guard reading
    ``is_absolute() or ".." in parts``:

        "/etc/passwd"           WindowsPath.is_absolute() is FALSE (rooted, no
                                drive) -> wrote C:\\etc\\passwd
        "D:pwned.csv"           drive-relative to ANOTHER drive -> wrote D:\\pwned.csv
        "file:///C:/pwned.csv"  resolved to C:pwned.csv -> wrote into the repo

    Joining first and then asking where the result ACTUALLY is answers the only
    question that matters, and answers it for the spellings nobody has thought
    of yet.

    Fails CLOSED. An OSError while resolving (an unreachable UNC share) is a
    refusal, never a pass: containment is the one thing that must not fail open.
    """
    base = Path(root).resolve()
    text = str(name or "").strip()
    if not text:
        raise WorkspacePathError("an output name is required")
    windows_name = PureWindowsPath(text)
    if "://" in text or windows_name.drive or ".." in windows_name.parts:
        raise WorkspacePathError(f"path {name!r} is not a relative output path")
    try:
        target = (base / text).resolve()
    except OSError as e:
        raise WorkspacePathError(f"path {name!r} is not usable: {e}") from e
    # `target == base` is the empty / "." case: a directory is not a file.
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
        wanted = _rel(project_id, target)
        root = project_root(project_id).resolve()
        candidates = [
            _rel(project_id, p)
            for p in root.rglob("*")
            if p.is_file() and _contained(project_id, p, root)
        ]
        matches = difflib.get_close_matches(wanted, candidates, n=5, cutoff=0.55)
        if not matches:
            stem = Path(wanted).stem
            matches = [c for c in candidates if Path(c).stem == stem][:5]
        hint = "" if not matches else "; closest existing file(s): " + ", ".join(matches)
        raise FileNotFoundError(f"{wanted} does not exist{hint}")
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
        # THE MARKER IS IN THE UNIT THE OFFSET IS IN, and it used to be in
        # neither. `max_bytes` names a CHARACTER budget -- `fh.read(n)` on a
        # text handle reads characters -- and `size` is real bytes from
        # `stat()`, and the old marker printed both under the word "bytes".
        # This function's own docstring eleven lines above says why that is the
        # bug and not a wording slip: the offset is in characters *"because an
        # offset it cannot compute from the marker it was shown is not an
        # offset it can use"*. A reader that took either number as its next
        # offset landed in the wrong place on any file with one multibyte
        # character, and the number it would most naturally take -- the file
        # size -- is past the end of a file it has barely started.
        #
        # So the marker states the one number that is directly reusable: where
        # this read STOPPED, in characters, which is exactly what `offset`
        # takes. `size_bytes` is still returned beside the content for anyone
        # who wants the file's size; it is simply not something to seek by.
        "content": (
            content + (
                f"\n\n... [TRUNCATED. Read to character {offset + len(content):,}; "
                f"read again with offset={offset + len(content)} for the rest.]"
                if truncated else ""
            )
            if content or not offset
            else (f"[offset {offset:,} is at or past the end of this file: it "
                  f"holds fewer than {offset:,} characters]")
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

#: A document's VALIDITY HEADER, carried with a hit that falls below it.
#:
#: MEASURED, field-t4h: `certification-notice-2024-r1.md` says
#: `Status: WITHDRAWN -- superseded ... Do not apply.` on line 3 and states its
#: figure on line 5. A search returns line 5. The run received the figure off a
#: rescinded notice and the word WITHDRAWN reached nothing -- verified absent
#: from every step observation in that run's artifact. Same shape for any user
#: grepping a policy repo, a standards registry or a contract store: the tool
#: shows the clause and eats the banner three lines above it.
#:
#: TWO HALVES, AND THE MEASUREMENT SAYS BOTH ARE LOAD-BEARING. Over 1,109
#: corpus documents: the STRUCTURE alone (any head `Key: Value`) fires 142
#: times for 4 right -- 128 of them `Region:`/`Period:` lines the FILENAME
#: already carries, at +19% to +35% of the observation on a broad search. The
#: WORDS alone (a validity word anywhere in the document) fire 136 times for 4
#: right, because 130 documents say "provisional" in ordinary prose and the one
#: WITHDRAWN drowns in them. Conjoined: 4 fires, 4 right, and 0 bytes added to
#: a hit in any of the other 1,105 documents.
#:
#: THE LIST IS OF KEY NAMES, NEVER OF VALUES. `Status`, `Supersedes`,
#: `Valid until` are metadata FIELD names that a document-management system, a
#: standards registry and a CHANGELOG all have; the value is copied verbatim and
#: never matched against anything. A lexicon-free variant was measured and
#: rejected -- keying on a shouted ALL-CAPS value catches this corpus and misses
#: a `Status: Draft` written in title case, which is less general, not more.
#:
#: WHAT IT REFUSES: to judge. `WITHDRAWN` and `IN FORCE` are carried
#: identically, no hit is filtered, reordered or suppressed, and a `Valid until`
#: date is copied rather than compared -- comparing means owning a clock and a
#: refusal, and this is retrieval.
#:
#: CEILING: the HEADER form only. A validity statement written as prose carries
#: no `Key:` and is invisible here -- that is 130 of the 133 documents in the
#: one corpus that has any, and chasing it is what buries the signal.
_VALIDITY_FIELD = re.compile(
    r"^(?:status|state|validity|supersed(?:es|ed[ _-]?by)|replaces|replaced[ _-]?by|"
    r"revision|revoked|rescinded|withdrawn|retracted|effective|expires?|"
    r"valid[ _-]?(?:until|to|from)|disposition)$", re.I)
#: A `Key: Value` metadata line, and the bound on where one may live. Rule C
#: returns the SAME 4 documents at every head bound from 4 to 40 lines, so 12 is
#: not a fitted knob: it is large enough for a YAML front-matter block and small
#: enough that a hit never becomes a read.
_HEADER_FIELD_LINE = re.compile(r"^\s{0,3}([A-Za-z][A-Za-z0-9 _/-]{0,24}):\s+(\S.*)$")
_HEADER_SCAN_LINES = 12
_HEADER_FIELDS_SHOWN = 3
_HEADER_VALUE_CHARS = 200
#: A FIFTH ceiling, in the spirit of the four above it. `text` is up to 2MB and
#: `text.split("\n", 12)` copies the whole remainder into its last element --
#: once per scanned file, for twelve lines. A prefix costs nothing, and a
#: document whose first 4,000 characters hold no newline has no header region
#: to find.
_HEADER_SCAN_CHARS = 4_000


def _validity_header(text: str) -> list[tuple[int, str]]:
    """`(line number, "Key: Value")` for each lifecycle field in the head region.

    Callers must not reach this for a file `boundaries.holds_source` claims --
    see `search_files`, which computes it only on the non-redacted branch so
    that a header can never become a second door into pipeline source.
    """
    out: list[tuple[int, str]] = []
    head = text[:_HEADER_SCAN_CHARS].split("\n")[:_HEADER_SCAN_LINES]
    for n, line in enumerate(head, 1):
        m = _HEADER_FIELD_LINE.match(line.rstrip("\r"))
        if m and _VALIDITY_FIELD.match(m.group(1).strip()):
            out.append((n, f"{m.group(1).strip()}: {m.group(2).strip()}"[:_HEADER_VALUE_CHARS]))
        if len(out) >= _HEADER_FIELDS_SHOWN:
            break
    return out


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

    A hit also carries `header` when the document's head region declares a
    document-lifecycle field ABOVE it -- `Status: WITHDRAWN`, `Supersedes:`,
    `Valid until:`. See `_VALIDITY_FIELD` for what that costs and refuses; the
    short version is that a line-level hit off a rescinded notice used to look
    exactly like one off a live notice, and the key is absent (not empty) on the
    1,105 of 1,109 corpus documents that declare no such field. It is computed
    only on the non-redacted branch below, so it never becomes a second door
    into the source this tool's moat exists to hold.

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

        # ON THE NON-REDACTED BRANCH ONLY. The moat above makes ONE judgement,
        # about the FILE, and this rides on it rather than making a second:
        # a file that holds source yields no header at all, so there is nothing
        # for the whole-string AST test to be handed a fragment of.
        header = [] if redact else _validity_header(text)

        for n, line in enumerate(text.splitlines(), 1):
            if len(matches) >= limit:
                break
            if not rx.search(line[:MAX_SEARCH_LINE]):
                continue
            # Only what sits ABOVE the hit: a hit ON the status line already
            # carries it, and repeating it would be the same fact twice.
            above = [h for ln, h in header if ln < n]
            matches.append({
                "path": rel,
                "line": n,
                #: ABSENT, not empty, when the document has no such field --
                #: which is 1,105 of 1,109 corpus documents, so a broad search
                #: pays 0-1% and nothing is displaced from the observation.
                **({"header": above} if above else {}),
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
#: How much of a NOTE is quoted. A note is prose, so there are no field names
#: to list and the first line is often a title ("Handover note") rather than
#: the content -- measured on the acceptance workspace, where the question the
#: run was supposed to answer sat on the SECOND line. Whitespace is collapsed
#: so one clipped span covers the opening of the note whatever its layout.
_NOTE_PEEK_CHARS = 140
#: The suffixes a note can have. Deliberately NOT every text suffix: a `.py` or
#: a `.log` opens with a shebang, an import or a timestamp, none of which say
#: what the file is for, and quoting them would spend the tree's budget on
#: noise. `.csv`/`.json` are annotated with their fields instead.
_NOTE_SUFFIXES = (".txt", ".md", ".rst")


def _peek_of(path: Path) -> str:
    """One bounded line about what is INSIDE a file. "" when nothing is known.

    Fields and a row count for a table, the opening of the prose for a note.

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

    AND FIELDS ALONE ARE NOT ENOUGH TO CHOOSE BETWEEN FILES, which is the half
    this now covers. MEASURED on the acceptance workspace -- a main table, a
    stale partial extract of it, a note, and a small file from another subject:
    the stale extract and the real table annotated IDENTICALLY, same six field
    names, separated in the listing by nothing but a byte count. And the note,
    which stated in plain English which file to use and what question to
    answer, annotated as "" -- a name and a byte count -- because every branch
    here was tabular. Three runs took the first entry and opened nothing else.

    So a table also reports HOW MANY ROWS it has, which is what distinguishes
    a 12-row table from a 3-row stub, and a note reports its opening words,
    which is the one case where the content IS the index. Neither costs a
    second read: the row count falls out of the peek that was already being
    taken for the header.

    THE ROW COUNT IS A HINT, NOT A MEASUREMENT, and it is labelled so. `12
    rows` is exact because the whole file fit inside the peek; `80+ rows` is a
    floor over a file that did not. `profile_dataset` remains the only thing
    that can be cited for a shape -- this is here to pick a file, not to
    report one.
    """
    try:
        suffix = path.suffix.lower()
        if suffix in (".csv", ".tsv"):
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                peek = fh.read(_FIELD_PEEK_BYTES)
            # Whether the peek is the WHOLE file decides whether the row count
            # is a count or a floor. `<` and not `<=`: a file exactly the size
            # of the peek is indistinguishable from a larger one from here.
            whole = len(peek) < _FIELD_PEEK_BYTES
            lines = [ln for ln in peek.splitlines() if ln.strip()]
            if not whole and len(lines) > 1:
                # The last line of a truncated peek is cut mid-row. Dropping it
                # keeps the floor honest in the direction that cannot mislead.
                lines = lines[:-1]
            sep = "\t" if suffix == ".tsv" else ","
            names = [c.strip().strip('"') for c in (lines[0] if lines else "").split(sep)
                     if c.strip()]
            # ponytail: newline count, not a CSV parse. A quoted field
            # containing a newline over-counts. Upgrade path is the csv module,
            # which `profile_dataset` already uses -- and which is the thing
            # that may be cited, so the ceiling costs a hint and not a claim.
            body = max(len(lines) - 1, 0)
            rows = f"{body} rows" if whole else f"{body}+ rows"
            return f"  {rows}  fields: {_shown(names)}" if names else f"  {rows}"
        if suffix in _NOTE_SUFFIXES:
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                opening = " ".join(fh.read(_FIELD_PEEK_BYTES).split())
            if not opening:
                return ""
            clipped = opening[:_NOTE_PEEK_CHARS]
            return "  opens: " + clipped + ("…" if len(opening) > len(clipped) else "")
        if suffix in (".json", ".jsonl", ".ndjson"):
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
    return f"  fields: {_shown(names)}" if names else ""


def _shown(names: list[str]) -> str:
    """The field names, capped, with the overflow counted rather than dropped."""
    shown = ", ".join(str(n)[:28] for n in names[:_FIELDS_SHOWN])
    more = f" +{len(names) - _FIELDS_SHOWN} more" if len(names) > _FIELDS_SHOWN else ""
    return f"{shown}{more}"


def workspace_tree(project_id: str, max_entries: int = 60) -> str:
    """A compact text view of the workspace, for putting in a prompt.

    WHAT IT SKIPPED IS NAMED, and that is not politeness. `list_files` orders
    NEWEST FIRST, so the entries this cuts are the OLDEST files -- and the
    commonest document of all, a data dictionary or a handover note uploaded
    before any work started, is exactly the oldest file. `... and 47 more`
    reads as "47 files that do not matter"; it means the opposite often enough
    that `affordances._documents` already says so in its own truncation branch.
    The ordering is stated with it, because a reader who does not know the list
    is ordered by modification time has no way to know that the top entry is
    the newest file and not the most relevant one.
    """
    listing = list_files(project_id)
    files = listing["files"][:max_entries]
    if not files:
        return "(workspace is empty)"
    root = project_root(project_id)
    lines = [
        f"  {f['path']}  ({f['size_bytes']:,} bytes)"
        + ("" if f["readable_as_text"] else "  [binary/data]")
        + _peek_of(root / f["path"])
        for f in files
    ]
    if listing["count"] > len(files):
        lines.append(
            f"  ... and {listing['count'] - len(files)} more files NOT listed here. This "
            "list is ordered by modification time, newest first, so the ones left out are "
            "the OLDEST — which is where a data dictionary or a handover note usually is. "
            "search_files(pattern) or list_files(pattern) reaches them."
        )
    return "\n".join(lines)
