import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Optional
import psutil

from app.config import settings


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
    ):
        self.success = success
        self.stdout = stdout
        self.stderr = stderr
        self.duration_sec = duration_sec
        self.peak_ram_mb = peak_ram_mb
        self.artifacts = artifacts
        self.error_message = error_message

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "duration_sec": round(self.duration_sec, 3),
            "peak_ram_mb": round(self.peak_ram_mb, 2),
            "artifacts": self.artifacts,
            "error_message": self.error_message,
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
    ) -> ExecutionResult:
        """Executes a Python snippet in a monitored subprocess with memory and time caps."""
        plots_dir = self.workspace_path / "plots"
        plots_dir.mkdir(parents=True, exist_ok=True)

        # Inject environment helper preamble.
        # matplotlib is optional: importing it unconditionally makes EVERY execution
        # fail with ModuleNotFoundError when the extra isn't installed.
        preamble = (
            "import os, sys\n"
            f"DATASET_PATH = {repr(str(dataset_path or ''))}\n"
            f"WORKSPACE_DIR = {repr(str(self.workspace_path))}\n"
            f"PLOTS_DIR = {repr(str(plots_dir))}\n"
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
        pre_existing_plots = {f.name for f in plots_dir.glob("*.png")}

        start_time = time.time()
        peak_ram_mb = 0.0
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
            child_env = {
                **os.environ,
                # Force UTF-8 in the child so print() of non-ASCII doesn't crash under
                # the Windows cp1252 console codepage.
                "PYTHONIOENCODING": "utf-8",
                "PYTHONUTF8": "1",
            }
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
            while proc.poll() is None:
                try:
                    mem_bytes = p.memory_info().rss
                    for child in p.children(recursive=True):
                        try:
                            mem_bytes += child.memory_info().rss
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            continue
                    mem_mb = mem_bytes / (1024 * 1024)
                    if mem_mb > peak_ram_mb:
                        peak_ram_mb = mem_mb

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
                        )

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
                        )
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    break
                time.sleep(0.05)

            proc.wait()
            duration = time.time() - start_time
            stdout, stderr = _drain()

            # Report only plots THIS execution produced.
            artifacts = [
                str(f.relative_to(self.workspace_path))
                for f in sorted(plots_dir.glob("*.png"))
                if f.name not in pre_existing_plots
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
        children = []
        try:
            children = parent.children(recursive=True)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
        for victim in (*children, parent):
            try:
                victim.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        try:
            proc.wait(timeout=5)
        except Exception:
            pass
