"""Deny model-authored code the two files it must never touch, plus a spawn and
socket ceiling.

Loaded by `site` in EVERY sandbox child (and every process that child spawns,
because `sandbox.py` puts this directory — and only this directory — on the
child's PYTHONPATH). `site` imports it before the script runs, so the hook is
armed before any generated code executes, and an audit hook cannot be removed
once installed.

What it blocks:
  * opening a `.env` file, and opening or sqlite-connecting to anything inside a
    `.labrynn/` directory — the provider key and the evidence ledger
    (`findings`, `gate_results`, `hypotheses`), the tables the anti-hallucination
    layer treats as ground truth;
  * creating any process that is not this same guarded interpreter — so
    `cmd /c type .env`, `os.system`, `os.exec*`/`os.spawn*`/`os.posix_spawn` and
    `python -S` / `-E` / `-I` (the interpreter flags that skip this file) are
    refused. A plain `sys.executable` child IS allowed, because it inherits the
    guard: that keeps multiprocessing / joblib workers working;
  * opening more than LABRYNN_SANDBOX_MAX_SOCKETS sockets.

Every refusal, and every process creation the hook could not classify, is
written to fd 2 as a `[LABRYNN-GUARD]` line. `sandbox.py` lifts those into
`ExecutionResult.security_events`, so an attempt is never silent even when the
script swallows the exception.

WHY IT IS ALL IN A CLOSURE: the previous version resolved its decision through
module globals (`if _blocked(args[0])`, `_DENY`). One line of sandboxed code —
`import sitecustomize; sitecustomize._blocked = lambda *a, **k: False` — disarmed
the whole guard, silently. Nothing the hook reads now lives in a namespace
generated code can reach: not the deny set, not the predicate, and not the path
helpers. Binding `os.path.normcase`/`os.fsdecode` to a local is NOT enough and a
first pass at this fix got that wrong - both re-look-up `os.fspath` from the `os`
module on every call, so `os.fspath = lambda p: 'harmless.txt'` still steered
them. Every decision here is therefore made with plain `str` methods on the path
the caller actually passed. The module is then sealed, so an attempt to rebind an
attribute on it is refused AND reported.

What it does NOT block, stated plainly: `ctypes` and a direct
`_winapi.CreateProcess` bypass the audited Python API entirely (the second is
reported, not refused, because CPython 3.12 hands that event unusable arguments
and refusing it would break multiprocessing). This is an in-process check, not
an OS boundary. See the ceiling paragraph in `sandbox.py`.
"""
import os
import sys


def _install() -> None:
    # Bind everything the hook will ever need NOW, as locals. After this
    # function returns there is no name anywhere — module global, module
    # attribute, or `os.<anything>` — whose rebinding changes a decision.
    fspath = os.fspath
    abspath = os.path.abspath
    raw_write = os.write
    fsenc = sys.getfilesystemencoding()

    def decode(b: bytes) -> str:
        """NOT `os.fsdecode`: that one calls the MODULE-LEVEL `os.fspath`
        internally, so a patched `os.fspath` makes it return an attacker's
        string for any bytes path. `bytes.decode` is a method on the object."""
        return b.decode(fsenc, "surrogateescape")

    def norm(s: str) -> str:
        """Slash-and-case normalise using ONLY `str` methods.

        NOT `os.path.normcase`: `ntpath.normcase`/`normpath` re-look-up
        `os.fspath` from the `os` module on every call, so one line of sandboxed
        code — `os.fspath = lambda p: 'harmless.txt'` — makes them return
        whatever the attacker wants. Binding `normcase` at install time does not
        help; the seam is INSIDE it. This was measured as a live bypass of the
        first version of this fix. `str` methods have no such seam.
        """
        return s.replace("\\", "/").lower()

    guard_low = norm(abspath(os.path.dirname(os.path.abspath(__file__))))
    interp_low = norm(abspath(sys.executable or ""))

    #: Absolute paths named explicitly by the parent (the .env actually in use
    #: and the live ledger DB). Read once, at import: unsetting the variable
    #: later cannot disarm what is already frozen here.
    deny = frozenset(
        p for p in (
            norm(abspath(x))
            for x in os.environ.get("LABRYNN_SANDBOX_DENY", "").split(os.pathsep)
            if x
        ) if p
    )

    #: DENIED DIRECTORIES, as prefixes. A deny entry naming a DIRECTORY must
    #: cover what is inside it, or the parent has to enumerate every file and
    #: the guard protects only what somebody remembered. The state root holds
    #: the ledger, the checkpoints, the artifact store, the prefix cache and
    #: two JSON files recording learned provider windows -- and a poisoned
    #: window bound is a number the harness LEARNS and then trusts, so a script
    #: that writes one shrinks every future prompt on that endpoint with
    #: nothing in the run looking wrong.
    deny_dirs = tuple(d.rstrip("/") + "/" for d in deny)

    #: THE CHEAP GATE, DERIVED RATHER THAN HARDCODED -- and it was hardcoded,
    #: and that silently disarmed this guard.
    #:
    #: `blocked` used to return False immediately unless the path contained
    #: ".env" or ".labrynn". That held while operational state lived at
    #: `backend/.labrynn/`. The day it moved to a per-user directory
    #: (`.../Local/Labrynn/state/`) the marker stopped appearing -- "Labrynn"
    #: without the leading dot -- so EVERY path under it took the early exit
    #: and the deny set below was never consulted. MEASURED: the ledger was
    #: BLOCKED at its old path and READABLE at its new one, by a move that
    #: touched nothing in this file.
    #:
    #: So the markers come from the deny list the parent actually sent. A new
    #: protected location arrives with its own marker and cannot be forgotten
    #: here. ".env" stays as a literal because it is matched by SHAPE below
    #: (any `.env.*`), not by being in the list.
    deny_markers = tuple({
        seg for path in deny for seg in path.split("/")[-2:] if seg
    } | {".env"})
    try:
        max_sockets = int(os.environ.get("LABRYNN_SANDBOX_MAX_SOCKETS") or 128)
    except ValueError:
        max_sockets = 128

    MARK = "[LABRYNN-GUARD]"
    DENY_MSG = (
        "Labrynn sandbox: '%s' is off limits to generated code. Provider secrets "
        "and the evidence ledger (findings, gate results, hypotheses) are not "
        "readable or writable from here - a script that could edit the ledger "
        "could certify its own numbers. The project's own data and workspace are "
        "open as normal."
    )
    SPAWN_MSG = (
        "Labrynn sandbox: refusing to start a process (%s). Only this same "
        "guarded interpreter may be spawned, and not with -S/-E/-I/-P, because a "
        "child that skips `site` has no guard and can read the provider key and "
        "the evidence ledger. Do the work in this process."
    )
    SOCKET_MSG = (
        "Labrynn sandbox: socket ceiling of %d reached. Analysis code that opens "
        "hundreds of sockets is exhausting the host, not analysing data."
    )
    TAMPER_MSG = (
        "Labrynn sandbox: the guard module is sealed; '%s' cannot be rebound. The "
        "audit hook does not read this module's attributes, so this would not "
        "have disarmed anything - but the attempt is recorded."
    )

    def report(kind: str, detail: str) -> None:
        """One line to fd 2. Not `sys.stderr`: that is rebindable, fd 2 is not.

        Written even when the caller catches the exception we raise next, which
        is the whole point — a swallowed PermissionError must still leave a mark
        the parent can find.
        """
        try:
            raw_write(2, ("%s %s: %s\n" % (MARK, kind, detail)).encode("utf-8", "replace"))
        except Exception:
            pass

    def blocked(path) -> bool:
        """True if `path` names a secret file or the evidence ledger.

        The cheap substring test runs first because this is called on EVERY open
        in the process, imports included. Both protected shapes contain one of
        the two markers, so a path without them cannot be in the deny set.

        The name-shape checks run on the RAW string through `norm`, which is
        pure `str`, so nothing generated code can rebind touches them. `abspath`
        is consulted only afterwards, as a bonus for the explicitly named deny
        targets; if it has been sabotaged the verdict is already decided.
        """
        try:
            raw = fspath(path)
        except (TypeError, ValueError):
            return False  # an int fd, or something that is not a path at all
        if isinstance(raw, bytes):
            raw = decode(raw)
        if not isinstance(raw, str):
            return False
        low = norm(raw)
        # The cheap gate, now derived from what the parent actually denied.
        # `.labrynn` is kept as a literal so a workspace-sibling state root
        # (the degraded fallback when the per-user directory is unwritable) is
        # still caught by shape, not only by being in the list.
        if ".labrynn" not in low and not any(m in low for m in deny_markers):
            return False
        parts = low.split("/")
        if ".labrynn" in parts:
            return True
        name = parts[-1] if parts else ""
        if name == ".env" or name.startswith(".env."):
            return True
        if low in deny or low.startswith(deny_dirs):
            return True
        try:
            full = norm(abspath(raw))
            return full in deny or full.startswith(deny_dirs)
        except Exception:
            return False

    #: Interpreter flags that skip `site` (and therefore this file) or ignore
    #: PYTHONPATH. A child carrying any of them is an unguarded interpreter.
    ESCAPE_FLAGS = set("SEIP")

    def spawn_verdict(event, args) -> str:
        """'' if this process creation is safe, else why it is not.

        Safe means: it is this exact interpreter, it carries no site/env-skipping
        flag, and it is not being handed an environment that drops the guard from
        PYTHONPATH. Such a child re-imports this file and is guarded in turn.
        """
        if event != "subprocess.Popen":
            return event  # os.system / os.exec* / os.spawn* / os.posix_spawn
        # Windows: (None, "<full command line>", cwd, env).
        # POSIX:   ("/path/exe", ["exe", "arg", ...], cwd, env).
        exe = args[0] if len(args) > 0 else None
        argv = args[1] if len(args) > 1 else None
        env = args[3] if len(args) > 3 else None

        def text(v):
            if isinstance(v, bytes):
                return decode(v)
            return v if isinstance(v, str) else ("" if v is None else str(v))

        if isinstance(argv, (str, bytes)):
            # A Windows command line, already quoted by list2cmdline.
            # Splitting on whitespace alone would tear a quoted
            # "C:\Program Files\...\python.exe" in half and refuse an
            # ordinary worker on any install whose path has a space in it.
            line = text(argv)
            if line.startswith('"'):
                head, _, rest = line[1:].partition('"')
                tokens = [head] + rest.split()
            else:
                tokens = line.split()
        elif isinstance(argv, (list, tuple)):
            tokens = [text(t) for t in argv]
        else:
            tokens = []
        tokens = [t.strip('"') for t in tokens]

        target = text(exe) or (tokens[0] if tokens else "")
        # `norm`, not `normcase(abspath(...))`: an attacker who has patched
        # `os.fspath` can make those return the interpreter's own path for ANY
        # executable, which turns this check into an allow-all.
        if not target or norm(target) != interp_low:
            return "not the guarded interpreter: %s" % (target or argv)

        # Only the tokens BEFORE the script / -c / -m are interpreter flags;
        # a "-S" inside a -c payload is data, not a flag.
        for tok in tokens[1:]:
            if tok in ("-c", "-m") or not tok.startswith("-"):
                break
            if not tok.startswith("--") and ESCAPE_FLAGS & set(tok[1:]):
                return "interpreter flag %s skips the guard" % tok

        if isinstance(env, dict):
            if guard_low not in norm(text(env.get("PYTHONPATH") or "")):
                return "child environment drops the guard from PYTHONPATH"
        return ""

    sockets = [0]
    popen_approved = [False]

    def hook(event, args):
        if event == "open" or event.startswith("sqlite3.connect"):
            if args and blocked(args[0]):
                report("denied-path", str(args[0]))
                raise PermissionError(DENY_MSG % (args[0],))
        elif event in (
            "subprocess.Popen", "os.system", "os.exec", "os.spawn",
            "os.posix_spawn", "os.startfile",
        ):
            why = spawn_verdict(event, args)
            if why:
                report("denied-spawn", why)
                popen_approved[0] = False
                raise PermissionError(SPAWN_MSG % (why,))
            popen_approved[0] = True
        elif event == "_winapi.CreateProcess":
            # CPython 3.12 hands this event unusable arguments, so it cannot be
            # classified. Refusing it would break multiprocessing on Windows,
            # which is a legitimate thing for analysis code to do. A creation
            # that did not come through the check above is therefore allowed but
            # RECORDED, so it can never be silent.
            # ponytail: report-not-refuse for this one event. Upgrade path: a job
            # object, which caps process creation at the OS level.
            if popen_approved[0]:
                popen_approved[0] = False
            else:
                report("spawn-unclassified", "_winapi.CreateProcess (not via subprocess)")
        elif event == "socket.__new__":
            sockets[0] += 1
            if sockets[0] > max_sockets:
                report("socket-ceiling", "opened %d sockets" % sockets[0])
                raise PermissionError(SOCKET_MSG % (max_sockets,))

    sys.addaudithook(hook)

    # Seal the module. Nothing above reads an attribute of it, so this changes
    # no decision — it exists so that the one-line disarm the reviewer used
    # (`sitecustomize._blocked = ...`) is refused and, more importantly, LOUD.
    class _Sealed(type(sys)):
        __slots__ = ()

        def __setattr__(self, name, value):
            report("tamper", "rebind sitecustomize.%s" % name)
            raise PermissionError(TAMPER_MSG % (name,))

        def __delattr__(self, name):
            report("tamper", "delete sitecustomize.%s" % name)
            raise PermissionError(TAMPER_MSG % (name,))

    try:
        sys.modules[__name__].__class__ = _Sealed
    except TypeError:  # pragma: no cover - only if some loader wrapped us
        report("tamper", "could not seal the guard module")


_install()
