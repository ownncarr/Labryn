"""Monitored subprocess execution for model-authored Python.

What this DOES enforce, measured and real: a wall-clock ceiling, a peak-RSS
ceiling that counts grandchildren, a disk-write ceiling, an open-handle ceiling,
a socket ceiling (counted in the child, by the guard), a kill-tree on breach, a
per-project working directory, and an environment with provider secrets and
PYTHONPATH stripped.

Two targets are also denied outright, by an audit hook installed in the child
before any generated code runs (see `sandbox_guard/sitecustomize.py`): provider
secrets (`.env`) and the evidence ledger (anything under `.labrynn/`). Those are
not "somewhere else on disk" problems — a script that reads `../../.env` has the
live API key, and a script that can WRITE `findings` and `gate_results` can
certify its own numbers, which makes the whole anti-hallucination layer
decorative. The hook is inherited by processes the child spawns, because the
guard directory is the child's entire PYTHONPATH.

What it does NOT enforce, stated plainly so nobody reads "sandbox" as more than
it is: there is no seccomp, no container, no chroot, no network namespace and no
user drop. Code run here has the filesystem and network privileges of the
backend process. Containment is by convention (cwd + injected paths), not by the
OS. Treat generated code as trusted-by-the-operator, not as untrusted input.

Process creation is audited too, and that is what closes the escape that used to
be the deny hook's headline ceiling. Only this same guarded interpreter may be
spawned, without `-S`/`-E`/`-I`/`-P` and without an environment that drops the
guard from PYTHONPATH — so a child is always guarded in turn, while joblib and
multiprocessing workers still work. `cmd /c type .env`, `os.system`, `os.exec*`,
`os.spawn*` and `python -S -c ...` are refused, and every refusal is written to
the child's stderr and lifted into `ExecutionResult.security_events`, which is
where a caller has to read it from. Stderr alone is not enough: a script can
catch the PermissionError and exit 0, and every observation builder that reads
this result prints stderr only on a NON-ZERO exit -- so on the swallowed path
this field is the only thing carrying the attempt to the run record, and a
caller that ignores it discards the whole record of the attempt. `to_dict`
ships it for exactly that reason.

And the ceiling on the deny hook specifically, because an overclaimed boundary
is worse than a named one: it is an in-process check, not an OS one. `ctypes`
and a direct `_winapi.CreateProcess` call the OS beneath the audited Python API
— the second is REPORTED but not refused, because CPython 3.12 hands that event
unusable arguments and refusing it blindly would break multiprocessing. So this
closes the whole accidental class and the casual deliberate one, and now the
scripted-escape class as well; it does not stop an adversary writing `ctypes`.
The only thing that would is a real OS boundary — a container, or a second OS
user that owns `.env` and `.labrynn/` — and that is not what this is.
"""
import os
import re
import hashlib
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Optional
import psutil

from app.config import settings

#: Environment variables never exposed to sandboxed, model-authored code.
_SECRET_ENV = re.compile(r"API_KEY|SECRET|TOKEN|PASSWORD|PASSWD|CREDENTIAL", re.I)


def is_secret_env(name: str) -> bool:
    """True if this environment variable must not reach model-authored code."""
    return bool(_SECRET_ENV.search(name))


def _plot_fingerprint(path: Path) -> tuple[int, int, int, str]:
    stat = path.stat()
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, digest.hexdigest()


#: Ships next to this module; contains ONLY `sitecustomize.py`, so putting it
#: on the child's PYTHONPATH exposes the guard and nothing else (in particular
#: not the `app` package, whose store module is the ledger's own writer).
_GUARD_DIR = Path(__file__).resolve().parent / "sandbox_guard"


def deny_paths() -> list[str]:
    """The absolute paths generated code may not open. Resolved at CALL time.

    The secrets are named explicitly rather than left to the guard's name
    matching, so a `.env` that has been moved is still covered.

    THE STATE ROOT IS NAMED AS A DIRECTORY, NOT AS THE FILES INSIDE IT, and the
    difference is the whole repair. This list used to enumerate three paths --
    `.env`, `.env.example` and `store.db_path()` -- which meant it protected
    the store and nothing else that lives beside it. By the time BUILDER-B1
    moved the provider stores out of the workspace, the directory already held
    `checkpoints.db`, the prefix cache, the artifact store and two JSON files
    recording learned provider windows and capabilities, and the guard covered
    none of them.

    A poisoned `llm_observed_windows.json` is the sharp case: it is a number
    the harness LEARNS and then trusts, so a script that writes one
    permanently shrinks every future prompt on that endpoint, and nothing in
    the run would look wrong. An enumeration protects what somebody remembered;
    a directory protects what the directory holds, including the next store
    nobody has written yet.

    `state_root()` and `db_path()` are both resolved per call -- the store's
    location follows `WORKSPACE_ROOT`, which is how every test that repoints
    the workspace gets its own database -- so this must not be cached either.
    `db_path()` is kept alongside rather than dropped: it is normally inside
    the state root, but an operator who has repointed only the database would
    otherwise lose the cover this list already gave them.
    """
    from app import store
    from app.config import state_root

    return [
        str(settings.BASE_DIR / ".env"),
        str(settings.BASE_DIR / ".env.example"),
        str(state_root()),
        str(store.db_path()),
    ]


#: The guard writes one line per refusal to fd 2 with this prefix. Kept here
#: (not imported from the guard) because the guard module is never importable by
#: the parent — it lives on the CHILD's path only.
_GUARD_MARK = "[LABRYNN-GUARD]"


def _security_events(stderr: str) -> list[str]:
    """Guard refusal lines the child wrote, in order, deduplicated."""
    seen: dict[str, None] = {}
    for line in stderr.splitlines():
        line = line.strip()
        if line.startswith(_GUARD_MARK):
            seen[line[len(_GUARD_MARK):].strip()] = None
    return list(seen)


def _handle_count(proc: "psutil.Process") -> int:
    """Open OS handles / file descriptors, whichever this platform reports."""
    counter = getattr(proc, "num_handles", None) or getattr(proc, "num_fds", None)
    if not counter:
        return 0
    try:
        return counter()
    except (psutil.Error, OSError):
        return 0


def _tree_bytes(root: Path) -> int:
    """Best-effort bytes currently under the workspace tree."""
    total = 0
    try:
        for path in root.rglob("*"):
            try:
                if path.is_file():
                    total += path.stat().st_size
            except OSError:
                continue
    except OSError:
        return total
    return total


#: Injected into every execution so a script's own randomness is pinned. A
#: pipeline you cannot trust to repeat is not reusable, and "it was a different
#: shuffle" is indistinguishable from "the data changed" after the fact.
_SEED = 42



class ExecutionResult:
    def __init__(
        self,
        success: bool,
        stdout: str,
        stderr: str,
        duration_sec: float,
        peak_ram_mb: float,
        artifacts: list[str],
        error_message: Optional[str] = None,
        security_events: Optional[list[str]] = None,
    ):
        self.success = success
        self.stdout = stdout
        self.stderr = stderr
        self.duration_sec = duration_sec
        self.peak_ram_mb = peak_ram_mb
        self.artifacts = artifacts
        self.error_message = error_message
        #: Guard refusals the child reported. A script can catch the
        #: PermissionError the guard raises and carry on as if nothing happened;
        #: the guard also writes a marker line to fd 2, and this field is where
        #: that lands so the attempt reaches the run record rather than dying in
        #: a `try/except` inside model-authored code.
        self.security_events = security_events or []

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "duration_sec": round(self.duration_sec, 3),
            "peak_ram_mb": round(self.peak_ram_mb, 2),
            "artifacts": self.artifacts,
            "error_message": self.error_message,
            "security_events": self.security_events,
        }


class ExecutionSandbox:
    """Isolated Python code execution environment with resource and runtime guardrails."""

    def __init__(self, workspace_path: Optional[Path] = None):
        self.workspace_path = workspace_path or settings.WORKSPACE_ROOT
        self.workspace_path.mkdir(parents=True, exist_ok=True)

    def execute_python(
        self,
        code: str,
        dataset_path: Optional[str] = None,
        max_time_sec: int = 30,
        max_ram_mb: int = 1024,
        max_disk_mb: int = 512,
        max_sockets: int = 128,
        max_handles: int = 4096,
    ) -> ExecutionResult:
        """Executes a Python snippet in a monitored subprocess with resource caps.

        Time and RAM are sampled here; disk writes and open handles too (psutil
        reports both per process). Sockets are capped inside the child by the
        audit guard, because there is no cheap way to count a process's sockets
        from outside on Windows.
        """
        # Only ever create these UNDER an existing workspace. `mkdir(parents=True)`
        # here would rebuild the whole tree for a project that was deleted while
        # this run was in flight — the run then finishes writing plots into a
        # workspace nobody can reach, and `delete_project` has no row left to
        # clean them up from. The deletion is the user's instruction; a run that
        # outlives it does not get to undo it.
        if self.workspace_path.is_dir():
            plots_dir = self.workspace_path / "plots"
            plots_dir.mkdir(parents=True, exist_ok=True)
            state_dir = self.workspace_path / "state"
            state_dir.mkdir(parents=True, exist_ok=True)

        # Inject environment helper preamble.
        # matplotlib is optional: importing it unconditionally makes EVERY execution
        # fail with ModuleNotFoundError when the extra isn't installed.
        #
        # save_state/load_state exist because every execution is a FRESH
        # interpreter: a name bound in step 2 is gone in step 3, so without a
        # place to put an intermediate frame the agent must re-derive its whole
        # upstream chain from the raw file inside every script it writes — which
        # is both slow and the source of transformation drift between steps.
        # Files on disk, not a live kernel: it survives a process restart, and a
        # later run (or a pipeline replay) can name the same checkpoint.
        preamble = (
            "import os, sys, random\n"
            "import pickle as _pickle\n"
            f"DATASET_PATH = {repr(str(dataset_path or ''))}\n"
            f"WORKSPACE_DIR = {repr(str(self.workspace_path))}\n"
            f"PLOTS_DIR = {repr(str(plots_dir))}\n"
            f"STATE_DIR = {repr(str(state_dir))}\n"
            # Reproducibility: the same script on the same data gives the same
            # answer. PYTHONHASHSEED is set on the child's environment, not here
            # — by the time this line runs the interpreter has already started.
            f"SEED = {_SEED}\n"
            "random.seed(SEED)\n"
            "try:\n"
            "    import numpy as _np\n"
            "    _np.random.seed(SEED)\n"
            "except ImportError:\n"
            "    pass\n"
            "def _state_path(name):\n"
            "    safe = ''.join(c for c in str(name) if c.isalnum() or c in '._-')\n"
            "    if not safe:\n"
            "        raise ValueError('state name must contain alphanumerics')\n"
            "    return os.path.join(STATE_DIR, safe + '.pkl')\n"
            "def save_state(name, obj):\n"
            "    p = _state_path(name)\n"
            "    with open(p, 'wb') as _f:\n"
            "        _pickle.dump(obj, _f)\n"
            "    return p\n"
            "def load_state(name):\n"
            "    with open(_state_path(name), 'rb') as _f:\n"
            "        return _pickle.load(_f)\n"
            "def has_state(name):\n"
            "    return os.path.exists(_state_path(name))\n"
            "def list_state():\n"
            "    return sorted(f[:-4] for f in os.listdir(STATE_DIR) if f.endswith('.pkl'))\n"
            "# Configure headless matplotlib when available\n"
            "try:\n"
            "    import matplotlib\n"
            "    matplotlib.use('Agg')\n"
            "except ImportError:\n"
            "    pass\n\n"
        )

        full_code = preamble + code

        with tempfile.NamedTemporaryFile(
            "w", suffix=".py", delete=False, encoding="utf-8"
        ) as script_file:
            script_file.write(full_code)
            script_path = script_file.name

        # Snapshot pre-existing plots so `artifacts` reports only what THIS run created.
        pre_existing_plots = {
            file.name: _plot_fingerprint(file) for file in plots_dir.glob("*.png")
        }

        start_time = time.time()
        peak_ram_mb = 0.0
        disk_mb = 0.0
        initial_disk_bytes = _tree_bytes(self.workspace_path)
        # Stream child output to temp files rather than PIPEs. With PIPEs the child
        # blocks once it fills the ~64KB OS buffer (nothing drains it until the poll
        # loop exits), so any script printing more than that would deadlock until the
        # timeout killed it and report a false "Timeout exceeded".
        out_file = tempfile.NamedTemporaryFile("w+", suffix=".out", delete=False, encoding="utf-8")
        err_file = tempfile.NamedTemporaryFile("w+", suffix=".err", delete=False, encoding="utf-8")
        out_path, err_path = out_file.name, err_file.name

        def _drain() -> tuple[str, str]:
            """Read whatever the child wrote, tolerating undecodable bytes."""
            for fh in (out_file, err_file):
                try:
                    fh.flush()
                except Exception:
                    pass
            try:
                with open(out_path, "r", encoding="utf-8", errors="replace") as fh:
                    so = fh.read()
            except OSError:
                so = ""
            try:
                with open(err_path, "r", encoding="utf-8", errors="replace") as fh:
                    se = fh.read()
            except OSError:
                se = ""
            return so, se

        try:
            # The child runs LLM-authored code. Inheriting os.environ wholesale
            # handed it every provider API key, and a single print(os.environ)
            # would put them into stdout — which the harness returns as an
            # "observation", persists to the step, and streams to the browser.
            # Nothing the sandbox legitimately does needs a secret.
            child_env = {k: v for k, v in os.environ.items() if not is_secret_env(k)}
            # Force UTF-8 in the child so print() of non-ASCII doesn't crash under
            # the Windows cp1252 console codepage.
            child_env["PYTHONIOENCODING"] = "utf-8"
            child_env["PYTHONUTF8"] = "1"
            # Deterministic string hashing (set ordering, dict-key ordering in
            # older paths). Must be in the ENVIRONMENT: setting it inside the
            # script is too late, the interpreter has already seeded.
            child_env["PYTHONHASHSEED"] = str(_SEED)
            # Do not let the child import the app package. `import app.store`
            # from generated code would hand it the integrity ledger's own
            # writer, complete with a connection helper.
            child_env.pop("PYTHONPATH", None)
            # ...and put back exactly one directory: the guard. `site` imports
            # `sitecustomize` from it before the script's first line runs, and
            # an audit hook cannot be removed once installed. PYTHONPATH is used
            # rather than a preamble line because it is inherited: a subprocess
            # or a joblib/multiprocessing worker the script spawns is guarded
            # too, and a preamble is trivially escaped by spawning one.
            child_env["PYTHONPATH"] = str(_GUARD_DIR)
            child_env["LABRYNN_SANDBOX_DENY"] = os.pathsep.join(deny_paths())
            child_env["LABRYNN_SANDBOX_MAX_SOCKETS"] = str(max_sockets)
            proc = subprocess.Popen(
                [sys.executable, script_path],
                stdout=out_file,
                stderr=err_file,
                cwd=str(self.workspace_path),
                env=child_env,
            )

            # Monitor process resource consumption, including any children it spawns
            # (a bare rss read misses multiprocessing/BLAS workers entirely).
            p = psutil.Process(proc.pid)
            kin: list[psutil.Process] = []
            tick = 0
            while proc.poll() is None:
                elapsed = time.time() - start_time
                if elapsed > max_time_sec:
                    self._kill_tree(proc)
                    so, se = _drain()
                    return ExecutionResult(
                        success=False,
                        stdout=so,
                        stderr=se or "Timeout exceeded",
                        duration_sec=elapsed,
                        peak_ram_mb=peak_ram_mb,
                        artifacts=[],
                        error_message=f"Process timed out after {max_time_sec} seconds",
                        security_events=_security_events(se),
                    )
                try:
                    # Re-enumerating descendants walks the whole process table on
                    # Windows, so it is the expensive half of a tick. Doing it
                    # every 4th tick buys a 2.5x faster RAM sample (less overshoot
                    # on a fast allocator) for LESS CPU than the old 50 ms loop.
                    if tick % 4 == 0:
                        try:
                            kin = p.children(recursive=True)
                        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                            kin = []
                    tick += 1

                    try:
                        mem_bytes = p.memory_info().rss
                    except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                        mem_bytes = 0
                    written = 0
                    try:
                        written = p.io_counters().write_bytes
                    except (AttributeError, psutil.Error, OSError):
                        pass  # io_counters is not universal; the cap degrades off
                    for child in kin:
                        try:
                            mem_bytes += child.memory_info().rss
                            written += child.io_counters().write_bytes
                        except (AttributeError, psutil.NoSuchProcess, psutil.AccessDenied,
                                psutil.Error, OSError):
                            continue
                    mem_mb = mem_bytes / (1024 * 1024)
                    if mem_mb > peak_ram_mb:
                        peak_ram_mb = mem_mb
                    if tick % 4 == 0:
                        written = max(
                            written,
                            _tree_bytes(self.workspace_path) - initial_disk_bytes,
                        )
                    disk_mb = max(disk_mb, written / (1024 * 1024))

                    if disk_mb > max_disk_mb:
                        self._kill_tree(proc)
                        so, se = _drain()
                        return ExecutionResult(
                            success=False,
                            stdout="",
                            stderr=se or "Disk write limit exceeded",
                            duration_sec=time.time() - start_time,
                            peak_ram_mb=peak_ram_mb,
                            artifacts=[],
                            error_message=f"Process terminated: Disk writes {disk_mb:.1f} MB exceeded ceiling of {max_disk_mb} MB",
                            security_events=_security_events(se),
                        )

                    handles = _handle_count(p)
                    if handles > max_handles:
                        self._kill_tree(proc)
                        so, se = _drain()
                        return ExecutionResult(
                            success=False,
                            stdout=so,
                            stderr=se or "Open handle limit exceeded",
                            duration_sec=time.time() - start_time,
                            peak_ram_mb=peak_ram_mb,
                            artifacts=[],
                            error_message=f"Process terminated: {handles} open handles exceeded ceiling of {max_handles}",
                            security_events=_security_events(se),
                        )

                    if peak_ram_mb > max_ram_mb:
                        self._kill_tree(proc)
                        so, se = _drain()
                        return ExecutionResult(
                            success=False,
                            stdout=so,
                            stderr=se or "Memory limit exceeded",
                            duration_sec=time.time() - start_time,
                            peak_ram_mb=peak_ram_mb,
                            artifacts=[],
                            error_message=f"Process terminated: Peak RAM {peak_ram_mb:.1f} MB exceeded ceiling of {max_ram_mb} MB",
                            security_events=_security_events(se),
                        )

                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    break
                except OSError:
                    pass
                # ponytail: 20 ms sampling, so a fast allocator still overshoots
                # the RAM ceiling by whatever it can allocate in one tick — it
                # was 287 MB against a 256 MB ceiling at 50 ms. Sampling can only
                # notice, never cap. Upgrade path: a hard rlimit on POSIX / a job
                # object on Windows, which caps at the OS level.
                time.sleep(0.02)

            proc.wait()
            duration = time.time() - start_time
            stdout, stderr = _drain()
            disk_mb = max(
                disk_mb,
                max(0, _tree_bytes(self.workspace_path) - initial_disk_bytes) / (1024 * 1024),
            )
            if disk_mb > max_disk_mb:
                return ExecutionResult(
                    success=False,
                    stdout="",
                    stderr=stderr or "Disk write limit exceeded",
                    duration_sec=duration,
                    peak_ram_mb=peak_ram_mb,
                    artifacts=[],
                    error_message=(
                        f"Process terminated: Disk writes {disk_mb:.1f} MB exceeded "
                        f"ceiling of {max_disk_mb} MB"
                    ),
                    security_events=_security_events(stderr),
                )

            # Report only plots THIS execution produced.
            artifacts = [
                str(f.relative_to(self.workspace_path))
                for f in sorted(plots_dir.glob("*.png"))
                if pre_existing_plots.get(f.name) != _plot_fingerprint(f)
            ]

            return ExecutionResult(
                success=(proc.returncode == 0),
                stdout=stdout,
                stderr=stderr,
                duration_sec=duration,
                # Report what was actually measured. A fabricated fallback here would
                # surface in the UI as a real resource reading.
                peak_ram_mb=peak_ram_mb,
                artifacts=artifacts,
                error_message=stderr if proc.returncode != 0 else None,
                security_events=_security_events(stderr),
            )

        except Exception as e:
            return ExecutionResult(
                success=False,
                stdout="",
                stderr=str(e),
                duration_sec=time.time() - start_time,
                peak_ram_mb=peak_ram_mb,
                artifacts=[],
                error_message=str(e),
            )
        finally:
            for fh in (out_file, err_file):
                try:
                    fh.close()
                except Exception:
                    pass
            for path in (script_path, out_path, err_path):
                try:
                    if path and os.path.exists(path):
                        os.remove(path)
                except OSError:
                    pass

    @staticmethod
    def _kill_tree(proc: subprocess.Popen) -> None:
        """Kill the child and everything it spawned.

        proc.kill() only signals the direct child; orphaned grandchildren keep
        running and keep consuming the RAM/CPU the limit was meant to cap.
        """
        try:
            parent = psutil.Process(proc.pid)
        except psutil.NoSuchProcess:
            return
        except (psutil.AccessDenied, OSError):
            try:
                proc.kill()
            except Exception:
                pass
            return
        children = []
        try:
            children = parent.children(recursive=True)
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            pass
        for victim in (*children, parent):
            try:
                victim.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                continue
        try:
            proc.wait(timeout=5)
        except Exception:
            pass
