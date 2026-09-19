"""What a project NEEDS, and why an attempt to run it failed.

THE GAP. Paper reproduction has five stages and stage 2 — "detect
requirements" — has no engine (FIELD H9). Nothing derives "this needs dataset X
or library Y" from a repository, and when a run fails the record says
`ExecutionFailed` and a traceback. "It did not reproduce" is not a finding.
"It failed on a version conflict between the pinned and the installed scipy" is
one, and they lead to different afternoons.

So this module answers two questions and deliberately refuses a third.

    detect      what a project declares it needs, across Python, R, Julia,
                Node and system packages, by PARSING manifests -- never by
                executing them
    classify    why an attempt failed, as one of seven causes, each carrying
                the RULE that fired and the EVIDENCE substring that decided it
    install     NOT DONE, and not because it is hard. See below.

WHY THERE IS NO INSTALLER, MEASURED
-----------------------------------
`ExecutionSandbox` runs the child under `sys.executable`, which is the
BACKEND'S OWN venv, and a probe from inside the sandbox wrote a file into
`.venv/Lib/site-packages/` and read it back. So `pip install` here does not
widen the boundary, it removes it: the audit hook in `sandbox_guard` lives in
the CHILD, while a package dropped into `site-packages` is imported by the
PARENT on its next start -- where there is no hook, no deny list and no secret
stripping. The `.env` the guard refuses today is a plain `open()` away
tomorrow. An installed package escapes the guard by waiting.

And building a real isolated env does not rescue it, because the guard refuses
to RUN one: a venv created inside the sandbox was created fine and then
`denied-spawn: not the guarded interpreter`. That refusal is correct. It also
means "isolated environment" and "guarded execution" are mutually exclusive
here -- you may have a second interpreter or you may have the guard, not both.

A taxonomy over attempts Labrynn DECLINES to make is still the instrument the
measurement needs. `Verdict.declined` is the bit that keeps "we could not"
separate from "we would not", so a count of failure classes can report both
without conflating them.

WHY THE ORDER OF THE RULES IS PART OF THE SPECIFICATION
-------------------------------------------------------
Three of the seven distinctions are ordering facts, not wording facts:

  * a POSIX-only stdlib module (`fcntl`) missing on Windows is OS
    incompatibility, not a missing dependency -- nothing is installable. It is
    therefore checked BEFORE the missing-name rule.
  * a missing executable raises the same `FileNotFoundError` as a missing CSV,
    so the binary rule is consulted BEFORE the data rule.
  * a `SyntaxError` is raised before the first statement runs, so it says the
    harness never produced a runnable invocation -- that is the command being
    unclear, not the code failing.

And the sharpest distinction is decided by a PROBE rather than by the wording
of the message: missing dependency versus version conflict is "is this name
resolvable in this interpreter?". Absent means missing; present-but-the-wrong-
shape means conflict. The probe is injectable so a test can decide it without
installing anything, and so that a caller probing a different interpreter than
this one gets an answer about that interpreter.

WHAT IT REFUSES TO GUESS. For R, Julia and Node there is no `find_spec`
equivalent reachable from here, so the missing/conflict split degrades to
pattern-matching and `rule` says so instead of claiming the same confidence.
`availability` returns "unknown" rather than "absent" when the toolchain itself
is not installed, because "I cannot tell" and "it is missing" are different
facts and only one of them is a reason to go looking for a package.
"""
from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import os
import re
import shutil
import time
import tomllib
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from app.engines.capabilities import ErrorClass

# --------------------------------------------------------------------------
# DETECTION
# --------------------------------------------------------------------------

#: Directories never walked. `.venv`/`node_modules` hold thousands of vendored
#: manifests belonging to dependencies rather than to the project, and reporting
#: those as "what this project needs" is worse than reporting nothing.
_SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv",
    "env", ".tox", ".mypy_cache", ".pytest_cache", "site-packages", ".idea",
    "build", "dist", ".eggs",
}

#: Depth below the project root still considered "this project". Deeper than
#: this and a manifest is almost always a vendored copy.
_MAX_DEPTH = 4


@dataclass(frozen=True)
class Dependency:
    """One declared requirement.

    `spec` is whatever the manifest said, verbatim and unparsed -- ">=1.4",
    "^4.18.0", "*". Version grammars differ per ecosystem and normalising them
    would mean inventing a comparison this module cannot honestly perform.
    `source` is the manifest-relative path, so a report can quote the line the
    operator has to edit.
    """

    ecosystem: str          # python | r | julia | node | system
    name: str
    spec: str = ""
    source: str = ""


def _txt(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


_REQ_LINE = re.compile(r"^\s*([A-Za-z0-9._-]+)\s*(\[[^\]]*\])?\s*(.*)$")


def _parse_requirements(text: str, src: str) -> list[Dependency]:
    out = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        # `-r other.txt`, `-e .`, `--index-url ...` are directives, not names.
        if not line or line.startswith("-"):
            continue
        m = _REQ_LINE.match(line)
        if m:
            out.append(Dependency("python", m.group(1), (m.group(3) or "").strip(), src))
    return out


def _parse_pyproject(text: str, src: str) -> list[Dependency]:
    try:
        doc = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, ValueError):
        return []
    out = []
    for item in (doc.get("project") or {}).get("dependencies") or []:
        m = _REQ_LINE.match(str(item))
        if m:
            out.append(Dependency("python", m.group(1), (m.group(3) or "").strip(), src))
    poetry = ((doc.get("tool") or {}).get("poetry") or {}).get("dependencies") or {}
    for name, spec in poetry.items():
        if str(name).lower() == "python":
            continue
        out.append(Dependency("python", str(name), spec if isinstance(spec, str) else "", src))
    return out


def _parse_package_json(text: str, src: str) -> list[Dependency]:
    try:
        doc = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return []
    out = []
    for block in ("dependencies", "devDependencies", "peerDependencies"):
        for name, spec in (doc.get(block) or {}).items():
            out.append(Dependency("node", str(name), str(spec), src))
    return out


#: R's DESCRIPTION folds continuation lines under an indent, and lists several
#: packages per field, each optionally carrying a parenthesised version.
_R_FIELD = re.compile(r"^(Depends|Imports|LinkingTo):(.*?)(?=^\S|\Z)", re.M | re.S)
_R_PKG = re.compile(r"([A-Za-z][A-Za-z0-9._]*)\s*(\([^)]*\))?")


def _parse_description(text: str, src: str) -> list[Dependency]:
    out = []
    for _, body in _R_FIELD.findall(text):
        for name, spec in _R_PKG.findall(body):
            if name.lower() == "r":  # the language itself, not a package
                continue
            out.append(Dependency("r", name, spec.strip("() ") if spec else "", src))
    return out


def _parse_renv_lock(text: str, src: str) -> list[Dependency]:
    try:
        doc = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return []
    return [
        Dependency("r", str(name), str((meta or {}).get("Version", "")), src)
        for name, meta in (doc.get("Packages") or {}).items()
    ]


def _parse_julia_project(text: str, src: str) -> list[Dependency]:
    try:
        doc = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, ValueError):
        return []
    compat = doc.get("compat") or {}
    return [
        Dependency("julia", str(name), str(compat.get(name, "")), src)
        for name in (doc.get("deps") or {})
    ]


#: `apt-get install -y libfoo-dev`, `apk add foo`, `yum install foo`. Options
#: are dropped; everything else on the line is a package name.
_SYS_INSTALL = re.compile(
    r"(?:apt-get|apt|apk|yum|dnf|brew)\s+(?:install|add)\s+([^\n&|;]+)", re.I
)


def _parse_system(text: str, src: str) -> list[Dependency]:
    out = []
    # Dockerfile line continuations make one logical command span many lines.
    joined = re.sub(r"\\\s*\n", " ", text)
    for chunk in _SYS_INSTALL.findall(joined):
        for token in chunk.split():
            if token.startswith("-") or "=" in token or token in ("&&", "\\"):
                continue
            out.append(Dependency("system", token, "", src))
    return out


#: filename (lowercased) -> parser. A file matched here is the ONLY thing read;
#: nothing in this module ever executes a manifest.
_MANIFESTS: dict[str, Callable[[str, str], list[Dependency]]] = {
    "pyproject.toml": _parse_pyproject,
    "package.json": _parse_package_json,
    "description": _parse_description,
    "renv.lock": _parse_renv_lock,
    "project.toml": _parse_julia_project,
    "dockerfile": _parse_system,
    "apt.txt": _parse_system,
}

#: `setup.py` declares its dependencies by RUNNING, which is exactly what this
#: module refuses to do. A project with one and no static manifest is reported
#: as UNDECLARED rather than as having no dependencies -- under-claiming, which
#: is the safe direction.
_OPAQUE = {"setup.py"}


def detect(root: Path | str) -> list[Dependency]:
    """Every dependency the project at `root` DECLARES, from manifests only.

    Deduplicated on (ecosystem, name, spec) and sorted, so two manifests
    naming the same package once is one requirement, while a genuine
    disagreement about the version survives as two rows -- that disagreement is
    itself a finding.
    """
    root = Path(root)
    found: list[Dependency] = []
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        if len(here.relative_to(root).parts) >= _MAX_DEPTH:
            dirnames[:] = []
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS and not d.startswith(".")]
        for filename in filenames:
            low = filename.lower()
            path = here / filename
            src = str(path.relative_to(root)).replace(os.sep, "/")
            parser = _MANIFESTS.get(low)
            if parser is None and low.startswith("requirements") and low.endswith(".txt"):
                parser = _parse_requirements
            if parser is not None:
                found.extend(parser(_txt(path), src))
    seen: dict[tuple[str, str, str], Dependency] = {}
    for dep in found:
        seen.setdefault((dep.ecosystem, dep.name.lower(), dep.spec), dep)
    return sorted(seen.values(), key=lambda d: (d.ecosystem, d.name.lower(), d.spec))


def undeclared_manifests(root: Path | str) -> list[str]:
    """Manifests present whose contents this module will not read.

    Today that is `setup.py`. Reporting it lets a caller say "there may be more
    requirements than I can see" instead of implying the list is complete.
    """
    root = Path(root)
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIRS and not d.startswith(".")]
        for filename in filenames:
            if filename.lower() in _OPAQUE:
                rel = (Path(dirpath) / filename).relative_to(root)
                out.append(str(rel).replace(os.sep, "/"))
    return sorted(out)


#: Which executable proves an ecosystem's toolchain is usable at all. Without
#: it, a package of that ecosystem is UNKNOWN rather than absent.
_TOOLCHAIN = {"r": "Rscript", "julia": "julia", "node": "node"}


def _python_present(name: str) -> bool:
    """True if this interpreter has `name`, as an import name OR a distribution.

    BOTH lookups are needed and the reason is a measured false negative, not a
    hypothetical. `detect` reads DISTRIBUTION names out of a manifest
    ("scikit-learn", "Pillow", "protobuf", "grpcio") while a traceback names
    the IMPORT ("sklearn", "PIL", "google.protobuf", "grpc"). Probing only
    `find_spec` reported eight of this backend's own installed requirements as
    absent -- which would have sent an operator installing what they already
    have, on the strength of a spelling.

    The fix is `importlib.metadata`, not an alias table: a hand-kept map of
    "distribution -> import name" is a list of the packages somebody happened
    to hit, and the stdlib already holds the real mapping.

    `find_spec` imports parent packages, so it can raise for a package whose
    `__init__` is broken -- which is emphatically not "absent".
    """
    try:
        if importlib.util.find_spec(name.replace("-", "_")) is not None:
            return True
    except (ImportError, ValueError, AttributeError):
        return True  # it exists and is broken; that is a conflict, not an absence
    try:
        importlib.metadata.distribution(name)
        return True
    except Exception:
        return False


def installed_version(name: str) -> str:
    """The installed distribution version, or "" if it cannot be determined."""
    try:
        return importlib.metadata.version(name)
    except Exception:
        return ""


def availability(deps: Iterable[Dependency]) -> dict[str, str]:
    """Per dependency: `present`, `absent`, or `unknown: <why>`.

    Keyed `"<ecosystem>:<name>"`. Only Python is answered from a real probe;
    the others are answered `unknown` unless their toolchain is missing
    entirely, which IS knowable and is a more useful thing to say.
    """
    out: dict[str, str] = {}
    for dep in deps:
        key = f"{dep.ecosystem}:{dep.name}"
        if dep.ecosystem == "python":
            out[key] = "present" if _python_present(dep.name) else "absent"
        elif dep.ecosystem == "system":
            out[key] = "present" if shutil.which(dep.name) else "unknown: not on PATH, may be a library"
        else:
            tool = _TOOLCHAIN.get(dep.ecosystem, "")
            out[key] = (
                f"unknown: no {tool} on this host"
                if tool and not shutil.which(tool)
                else f"unknown: no probe for {dep.ecosystem} packages"
            )
    return out


# --------------------------------------------------------------------------
# CLASSIFICATION
# --------------------------------------------------------------------------


class Failure(str, Enum):
    """Why an attempt failed. Seven causes, each with a different next action."""

    MISSING_DEPENDENCY = "missing_dependency"
    VERSION_CONFLICT = "version_conflict"
    OS_INCOMPATIBLE = "os_incompatible"
    DATA_MISSING = "data_missing"
    COMMAND_UNCLEAR = "command_unclear"
    RUNTIME_FAILURE = "runtime_failure"
    RESULT_MISMATCH = "result_mismatch"


#: The loop already owns retry semantics (`capabilities.ErrorClass`, enforced by
#: `recovery.py`). Mapping into it rather than inventing a second policy is what
#: stops this engine from disagreeing with the refusal guard about whether a
#: thing may be tried again.
RETRY_SEMANTICS: dict[Failure, ErrorClass] = {
    Failure.MISSING_DEPENDENCY: ErrorClass.CAPABILITY_UNAVAILABLE,
    Failure.OS_INCOMPATIBLE: ErrorClass.CAPABILITY_UNAVAILABLE,
    Failure.VERSION_CONFLICT: ErrorClass.RETRYABLE_MODIFIED,
    Failure.DATA_MISSING: ErrorClass.RETRYABLE_MODIFIED,
    Failure.COMMAND_UNCLEAR: ErrorClass.RETRYABLE_MODIFIED,
    Failure.RUNTIME_FAILURE: ErrorClass.RETRYABLE_TRANSIENT,
    Failure.RESULT_MISMATCH: ErrorClass.TERMINAL_PERMANENT,
}


@dataclass(frozen=True)
class Verdict:
    """One classification, arguable rather than merely asserted.

    `rule` names the check that fired and `evidence` quotes the substring that
    decided it, so a reader can disagree with a specific step instead of with a
    label. `declined` is True when Labrynn refused the attempt rather than
    failing at it -- the two must never be counted together.
    """

    failure: Failure
    rule: str
    evidence: str
    subject: str
    next_action: str
    declined: bool = False

    @property
    def retry(self) -> ErrorClass:
        return RETRY_SEMANTICS[self.failure]

    def to_dict(self) -> dict[str, Any]:
        return {
            "failure": self.failure.value,
            "rule": self.rule,
            "evidence": self.evidence,
            "subject": self.subject,
            "nextAction": self.next_action,
            "declined": self.declined,
            "retry": self.retry.value,
        }


#: Stdlib modules that exist only on POSIX. Missing one on Windows is an OS
#: fact -- no package provides it -- so this is consulted BEFORE the
#: missing-dependency rule, which would otherwise send an operator shopping.
_POSIX_ONLY = {
    "fcntl", "pwd", "grp", "termios", "resource", "syslog", "posix", "crypt",
    "nis", "spwd", "readline", "pty", "tty",
}

#: Extensions that make a missing path DATA rather than a missing executable.
_DATA_EXT = {
    ".csv", ".tsv", ".txt", ".json", ".parquet", ".h5", ".hdf5", ".nc", ".rds",
    ".rdata", ".xlsx", ".xls", ".zip", ".gz", ".npy", ".npz", ".pkl", ".feather",
    ".dta", ".sav", ".fits", ".mat",
}

_RE = {
    "py_missing": re.compile(r"ModuleNotFoundError: No module named '([^']+)'"),
    "py_import_missing": re.compile(r"ImportError: No module named '?([A-Za-z0-9_.]+)"),
    "py_symbol": re.compile(r"cannot import name '([^']+)' from '([^']+)'"),
    "py_attr": re.compile(r"module '([^']+)' has no attribute '([^']+)'"),
    "node_missing": re.compile(r"Cannot find module '([^']+)'"),
    "r_missing": re.compile(r"there is no package called ['‘]([^'’]+)"),
    "julia_missing": re.compile(r"Package ([A-Za-z0-9_]+) not found"),
    "binary_missing": re.compile(
        r"(?:([^\s:]+): command not found"
        r"|'([^']+)' is not recognized as an internal or external command"
        r"|([A-Za-z0-9_.-]+): not found)"
    ),
    "resolver": re.compile(
        r"(ResolutionImpossible|conflicting dependencies|version conflict"
        r"|but you have [A-Za-z0-9_.-]+ [0-9]|is incompatible with)", re.I),
    #: Split out from `resolver` because it is TWO causes wearing one sentence.
    #: "No matching distribution found for torch==1.9.0" means the pin cannot be
    #: satisfied on this Python/platform -- a version conflict. The same line
    #: without a specifier means the index has never heard of the package -- a
    #: missing dependency. The specifier is the discriminator, and it is right
    #: there in the message.
    "no_distribution": re.compile(
        r"No matching distribution found for\s*([A-Za-z0-9._-]+)\s*"
        r"([=<>!~]=?[^\s]+)?", re.I),
    "abi": re.compile(r"(numpy\.dtype size changed|binary incompatibility|undefined symbol:)"),
    "platform": re.compile(
        r"(WinError 193|not supported on this platform|only supported on"
        r"|Exec format error|is not a valid Win32 application"
        r"|cannot open shared object file)", re.I),
    "file_missing": re.compile(
        r"(?:FileNotFoundError|IsADirectoryError|NotADirectoryError)[^\n]*?'([^']+)'"),
    "no_such_file": re.compile(r"No such file or directory:?\s*'?([^'\n]+)'?"),
    "empty_data": re.compile(r"(EmptyDataError|No columns to parse from file)"),
    "http_404": re.compile(r"(HTTP Error 404|404 Client Error|status[ _]code[ =:]+404)"),
    "syntax": re.compile(r"\b(SyntaxError|IndentationError|TabError):"),
    "usage": re.compile(r"(the following arguments are required|unrecognized arguments"
                        r"|invalid choice:)"),
    "ceiling": re.compile(
        r"(Process timed out after \d+ seconds|Peak RAM [\d.]+ MB exceeded"
        r"|Disk writes [\d.]+ MB exceeded|\d+ open handles exceeded)"),
    "last_exception": re.compile(r"^([A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception|Exit)[^\n]*)$", re.M),
}

_ECOSYSTEM_HINT = {
    "node_missing": "node", "r_missing": "r", "julia_missing": "julia",
    "binary_missing": "system",
}


def _looks_like_data(subject: str) -> bool:
    return (
        "/" in subject or "\\" in subject
        or Path(subject).suffix.lower() in _DATA_EXT
    )


def _first(pattern_key: str, text: str) -> Optional[re.Match]:
    return _RE[pattern_key].search(text)


def classify(
    text: str,
    *,
    success: bool = False,
    security_events: Iterable[str] = (),
    claim_matched: Optional[bool] = None,
    probe: Optional[Callable[[str], bool]] = None,
) -> Optional[Verdict]:
    """Why this attempt failed, or None if it did not fail.

    `text` is everything the attempt said -- stderr and stdout concatenated is
    fine, and is what `classify_result` passes, because R and Node put their
    diagnostics on stdout as readily as on stderr.

    `probe(name) -> bool` answers "is this top-level Python name resolvable?".
    It is injected so a test can exercise the missing/conflict split without
    installing anything, and so a caller asking about a DIFFERENT interpreter
    gets an answer about that interpreter rather than about this one. Default
    is this process.

    `claim_matched` is the adjudication result when a claim was registered. A
    zero-exit run with no claim returns None: a success with nothing to check
    is a success, not an unclassifiable.
    """
    probe = probe or _python_present
    text = text or ""
    events = [e for e in security_events if e]

    # -- the run succeeded: only an unmatched CLAIM makes that a failure -----
    if success:
        if claim_matched is False:
            return Verdict(
                Failure.RESULT_MISMATCH, "claim-not-matched", "exit 0, claim unmatched", "",
                "Hand to reproduce.adjudicate: the code ran and the number disagrees. "
                "This is a claim to arbitrate, not an environment to repair. "
                "Do not reinstall anything.",
            )
        return None

    # -- 1. a ceiling this harness imposed, not a defect in the code ---------
    m = _first("ceiling", text)
    if m:
        return Verdict(
            Failure.RUNTIME_FAILURE, "resource-ceiling", m.group(1), "",
            f"The attempt hit a harness ceiling ({m.group(1)}). Raise that specific "
            "ceiling or reduce the work; nothing about the environment is wrong.",
        )

    # -- 2. Labrynn refused the attempt. NOT the same as failing at it -------
    if events:
        return Verdict(
            Failure.COMMAND_UNCLEAR, "sandbox-refusal", "; ".join(events)[:300], "",
            "The attempt needs something the sandbox refuses to do. Ask the operator "
            "to supply the result out of band or to restate the task; do not retry, "
            "and do not relax the boundary to make it pass.",
            declined=True,
        )

    # -- 3. OS facts, BEFORE the missing-name rule ---------------------------
    m = _first("py_missing", text) or _first("py_import_missing", text)
    if m and m.group(1).split(".")[0] in _POSIX_ONLY:
        name = m.group(1).split(".")[0]
        return Verdict(
            Failure.OS_INCOMPATIBLE, "posix-only-stdlib-module", m.group(0), name,
            f"'{name}' is POSIX-only stdlib; no package provides it on this OS. "
            "The method needs a different platform or a container. Do not search "
            "for a package.",
        )
    m2 = _first("platform", text)
    if m2:
        return Verdict(
            Failure.OS_INCOMPATIBLE, "platform-error", m2.group(1), "",
            "The build or binary does not run on this OS or architecture. "
            "Name the platform the method requires; installing cannot fix it.",
        )

    # -- 4. the resolver said so outright ------------------------------------
    m2 = _first("resolver", text)
    if m2:
        return Verdict(
            Failure.VERSION_CONFLICT, "resolver-refused", m2.group(1), "",
            "The declared versions cannot be satisfied together. Report the "
            "conflicting specs and ask the operator to pin; never retry unchanged.",
        )
    m2 = _first("no_distribution", text)
    if m2:
        name, pin = m2.group(1), (m2.group(2) or "").strip()
        if pin:
            return Verdict(
                Failure.VERSION_CONFLICT, "pinned-version-unavailable", m2.group(0), name,
                f"'{name}{pin}' does not exist for this Python or platform, though "
                f"'{name}' does. Report the pin and ask the operator which version "
                "they can supply; the package itself is not missing.",
            )
        return Verdict(
            Failure.MISSING_DEPENDENCY, "no-such-distribution", m2.group(0), name,
            f"No package named '{name}' is published. Check the spelling against "
            "the manifest and report it; Labrynn will not install it either way.",
        )
    m2 = _first("abi", text)
    if m2:
        return Verdict(
            Failure.VERSION_CONFLICT, "abi-mismatch", m2.group(1), "",
            "A compiled package was built against a different version of its "
            "dependency. Report both versions and ask the operator to reinstall "
            "the pair together.",
        )

    # -- 5. a Python name is absent -- confirmed by probing, not assumed -----
    if m:
        name = m.group(1).split(".")[0]
        if probe(name):
            return Verdict(
                Failure.VERSION_CONFLICT, "present-here-absent-there", m.group(0), name,
                f"'{name}' resolves in this interpreter but not in the one that ran. "
                "The attempt used a different environment; report which, rather than "
                "treating the package as missing.",
            )
        return Verdict(
            Failure.MISSING_DEPENDENCY, "python-module-absent", m.group(0), name,
            f"'{name}' is not installed and Labrynn will not install it. Report it "
            "as a prerequisite, with the manifest line that declares it, and let "
            "the operator install it.",
        )

    # -- 6. the name resolves and the SHAPE is wrong -> conflict -------------
    for key, mod_group, sym_group in (("py_symbol", 2, 1), ("py_attr", 1, 2)):
        m2 = _first(key, text)
        if not m2:
            continue
        module = m2.group(mod_group).split(".")[0]
        symbol = m2.group(sym_group)
        if probe(module):
            version = installed_version(module)
            seen = f" (installed: {version})" if version else ""
            return Verdict(
                Failure.VERSION_CONFLICT, "symbol-absent-from-installed-version",
                m2.group(0), module,
                f"'{module}'{seen} is installed but does not provide '{symbol}'. "
                "Report the required spec beside the installed version and ask the "
                "operator to pin; reinstalling the same version cannot help.",
            )
        return Verdict(
            Failure.MISSING_DEPENDENCY, "python-module-absent-via-symbol",
            m2.group(0), module,
            f"'{module}' is not installed. Report it as a prerequisite; "
            "Labrynn will not install it.",
        )

    # -- 7. other ecosystems: pattern only, and the rule name says so --------
    for key in ("node_missing", "r_missing", "julia_missing"):
        m2 = _first(key, text)
        if m2:
            eco = _ECOSYSTEM_HINT[key]
            return Verdict(
                Failure.MISSING_DEPENDENCY, f"{eco}-package-absent-pattern-only",
                m2.group(0), m2.group(1),
                f"The {eco} package '{m2.group(1)}' is not installed. Report it as a "
                f"prerequisite for the operator's {eco} toolchain. No probe exists "
                "here, so this cannot be distinguished from a version problem.",
            )

    # -- 8. a missing EXECUTABLE, before the missing-file rule ---------------
    m2 = _first("binary_missing", text)
    if m2:
        name = next(g for g in m2.groups() if g)
        if not _looks_like_data(name):
            return Verdict(
                Failure.MISSING_DEPENDENCY, "system-binary-absent", m2.group(0), name,
                f"The executable '{name}' is not on PATH. Report it as a system "
                "prerequisite; Labrynn will not install system packages.",
            )

    # -- 9. a missing PATH is data ------------------------------------------
    m2 = _first("file_missing", text) or _first("no_such_file", text)
    if m2:
        subject = m2.group(1).strip().strip("'\"")
        if _looks_like_data(subject):
            return Verdict(
                Failure.DATA_MISSING, "path-absent", m2.group(0)[:200], subject,
                f"'{subject}' does not exist. Name the exact path and what expects "
                "it, and route to acquisition. This is not a code defect and not a "
                "package to install.",
            )
        return Verdict(
            Failure.DATA_MISSING, "path-absent-unclassified-kind", m2.group(0)[:200], subject,
            f"'{subject}' does not exist. It has no path separator or data "
            "extension, so whether it is an input file or an executable is "
            "undecided here -- say so rather than guessing.",
        )
    if _first("empty_data", text):
        return Verdict(
            Failure.DATA_MISSING, "input-empty", _first("empty_data", text).group(1), "",
            "The input exists and holds no rows. Re-acquire it and compare sizes; "
            "an empty read is not a parse failure.",
        )
    if _first("http_404", text):
        return Verdict(
            Failure.DATA_MISSING, "source-404", _first("http_404", text).group(1), "",
            "The published source returned 404. Record the dead URL and ask for a "
            "current location; do not retry the same address.",
        )

    # -- 10. the harness never produced a runnable invocation ----------------
    m2 = _first("syntax", text)
    if m2:
        return Verdict(
            Failure.COMMAND_UNCLEAR, "does-not-compile", m2.group(1), "",
            "The script failed to compile, so nothing in it ran. The harness did not "
            "produce a valid invocation -- fix the generated command, do not debug "
            "the target's logic.",
        )
    m2 = _first("usage", text)
    if m2:
        return Verdict(
            Failure.COMMAND_UNCLEAR, "entry-point-usage-error", m2.group(1), "",
            "The entry point rejected its arguments before running. Ask for the exact "
            "command the authors used; this is a specification gap, not a defect.",
        )

    # -- 11. it ran, and it broke -------------------------------------------
    hits = _RE["last_exception"].findall(text)
    return Verdict(
        Failure.RUNTIME_FAILURE, "unmatched-exception",
        (hits[-1].strip() if hits else (text.strip().splitlines() or [""])[-1])[:200], "",
        "The code ran and raised for a reason the environment does not explain. "
        "Read the deepest frame; do not change the environment.",
    )


def classify_result(result: Any, *, claim_matched: Optional[bool] = None,
                    probe: Optional[Callable[[str], bool]] = None) -> Optional[Verdict]:
    """`classify` over a `sandbox.ExecutionResult`.

    Reads `error_message` as well as the two streams because the sandbox's own
    ceiling messages live only there -- a timeout writes "Timeout exceeded" to
    stderr and the numbers to `error_message`.
    """
    text = "\n".join(
        str(getattr(result, attr, "") or "")
        for attr in ("stderr", "stdout", "error_message")
    )
    return classify(
        text,
        success=bool(getattr(result, "success", False)),
        security_events=getattr(result, "security_events", ()) or (),
        claim_matched=claim_matched,
        probe=probe,
    )


# --------------------------------------------------------------------------
# THE ATTEMPT LOG
# --------------------------------------------------------------------------

#: One JSON object per line under the workspace. Append-only and never read
#: back by this module: a counter that the thing being counted can rewrite is
#: not a measurement. JSONL rather than a table because a partial line is
#: recoverable and no migration is owed.
LOG_NAME = "env_attempts.jsonl"


def log_attempt(workspace: Path | str, *, action: str, subject: str = "",
                verdict: Optional[Verdict] = None, reason: str = "",
                extra: Optional[dict[str, Any]] = None) -> Path:
    """Record one environment attempt. Returns the log path.

    `action` is what Labrynn did -- `classified`, `declined-install`,
    `detected`. A DECLINED install is logged with the same weight as a failure,
    because the measurement M5 needs is how often each cause occurs, and a
    cause Labrynn refuses to act on still occurred.
    """
    path = Path(workspace) / LOG_NAME
    row: dict[str, Any] = {"at": time.time(), "action": action}
    if subject:
        row["subject"] = subject
    if reason:
        row["reason"] = reason
    if verdict is not None:
        row.update(verdict.to_dict())
    if extra:
        row["extra"] = extra
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, default=str) + "\n")
    except OSError:
        pass  # a log that cannot be written must not fail the run it describes
    return path


def decline_install(workspace: Path | str, dep: Dependency) -> Verdict:
    """The only "installation" path there is: refuse, classify, and record.

    The refusal is not a stub. It is the honest outcome of the boundary
    measured in this module's header, and logging it is what lets a run report
    "three missing dependencies, none installed" instead of "failed".
    """
    verdict = Verdict(
        Failure.MISSING_DEPENDENCY, "install-declined-by-policy",
        f"{dep.ecosystem}:{dep.name}{(' ' + dep.spec) if dep.spec else ''}",
        dep.name,
        f"'{dep.name}' is declared in {dep.source or 'the project'} and is not "
        "installed. Labrynn does not install third-party code, because the sandbox "
        "runs the backend's own interpreter and an installed package is imported "
        "by the unguarded parent. Ask the operator to install it.",
        declined=True,
    )
    log_attempt(workspace, action="declined-install", subject=dep.name, verdict=verdict)
    return verdict
