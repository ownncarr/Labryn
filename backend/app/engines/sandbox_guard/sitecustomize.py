"""Deny model-authored code the two files it must never touch.

Loaded by `site` in EVERY sandbox child (and every process that child spawns,
because `sandbox.py` puts this directory — and only this directory — on the
child's PYTHONPATH). `site` imports it before the script runs, so the hook is
armed before any generated code executes, and an audit hook cannot be removed
once installed.

What it blocks: opening a `.env` file, and opening or sqlite-connecting to
anything inside a `.labrynn/` directory. That is the provider key and the
evidence ledger — `findings`, `gate_results`, `hypotheses` — the tables the
anti-hallucination layer treats as ground truth. Everything else, including the
project's own data, is untouched.

What it does NOT block, stated plainly: `python -E` or `python -S` skips this
file, `ctypes` bypasses the interpreter entirely, and this is an in-process
check, not an OS boundary. See the ceiling paragraph in `sandbox.py`.
"""
import os
import sys

#: Absolute paths named explicitly by the parent (the .env actually in use and
#: the live ledger DB). Read once, at import: unsetting the variable later
#: cannot disarm what is already frozen here.
_DENY = frozenset(
    p for p in (
        os.path.normcase(os.path.abspath(x))
        for x in os.environ.get("LABRYNN_SANDBOX_DENY", "").split(os.pathsep)
        if x
    ) if p
)


def _blocked(path) -> bool:
    """True if `path` names a secret file or the evidence ledger.

    The cheap substring test runs first because this is called on EVERY open in
    the process, imports included. Both protected shapes contain one of the two
    markers, so a path without them cannot be in the deny set either.
    """
    try:
        raw = os.fspath(path)
    except (TypeError, ValueError):
        return False  # an int fd, or something that is not a path at all
    if isinstance(raw, bytes):
        raw = os.fsdecode(raw)
    if not isinstance(raw, str):
        return False
    low = raw.lower()
    if ".env" not in low and ".labrynn" not in low:
        return False
    full = os.path.normcase(os.path.abspath(raw))
    if full in _DENY:
        return True
    parts = full.replace("\\", "/").split("/")
    if ".labrynn" in parts:
        return True
    name = parts[-1] if parts else ""
    return name == ".env" or name.startswith(".env.")


_MESSAGE = (
    "Labrynn sandbox: '%s' is off limits to generated code. Provider secrets and "
    "the evidence ledger (findings, gate results, hypotheses) are not readable or "
    "writable from here - a script that could edit the ledger could certify its "
    "own numbers. The project's own data and workspace are open as normal."
)


def _audit(event, args):
    if not args:
        return
    if event == "open" or event.startswith("sqlite3.connect"):
        if _blocked(args[0]):
            raise PermissionError(_MESSAGE % args[0])


sys.addaudithook(_audit)
