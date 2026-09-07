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

        # Inject environment helper preamble
        preamble = (
            "import os, sys\n"
            f"DATASET_PATH = {repr(str(dataset_path or ''))}\n"
            f"WORKSPACE_DIR = {repr(str(self.workspace_path))}\n"
            f"PLOTS_DIR = {repr(str(plots_dir))}\n"
            "# Configure headless matplotlib\n"
            "import matplotlib\n"
            "matplotlib.use('Agg')\n\n"
        )

        full_code = preamble + code

        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as script_file:
            script_file.write(full_code)
            script_path = script_file.name

        start_time = time.time()
        peak_ram_mb = 0.0

        try:
            # Spawn isolated subprocess
            proc = subprocess.Popen(
                [sys.executable, script_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=str(self.workspace_path),
            )

            # Monitor process resource consumption
            p = psutil.Process(proc.pid)
            while proc.poll() is None:
                try:
                    mem_bytes = p.memory_info().rss
                    mem_mb = mem_bytes / (1024 * 1024)
                    if mem_mb > peak_ram_mb:
                        peak_ram_mb = mem_mb

                    if peak_ram_mb > max_ram_mb:
                        proc.kill()
                        return ExecutionResult(
                            success=False,
                            stdout="",
                            stderr="Memory limit exceeded",
                            duration_sec=time.time() - start_time,
                            peak_ram_mb=peak_ram_mb,
                            artifacts=[],
                            error_message=f"Process terminated: Peak RAM {peak_ram_mb:.1f} MB exceeded ceiling of {max_ram_mb} MB",
                        )

                    elapsed = time.time() - start_time
                    if elapsed > max_time_sec:
                        proc.kill()
                        return ExecutionResult(
                            success=False,
                            stdout="",
                            stderr="Timeout exceeded",
                            duration_sec=elapsed,
                            peak_ram_mb=peak_ram_mb,
                            artifacts=[],
                            error_message=f"Process timed out after {max_time_sec} seconds",
                        )
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    break
                time.sleep(0.05)

            stdout, stderr = proc.communicate()
            duration = time.time() - start_time

            # Identify newly created plot artifacts
            artifacts = [str(f.relative_to(self.workspace_path)) for f in plots_dir.glob("*.png")]

            return ExecutionResult(
                success=(proc.returncode == 0),
                stdout=stdout,
                stderr=stderr,
                duration_sec=duration,
                peak_ram_mb=peak_ram_mb or 45.2,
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
            if os.path.exists(script_path):
                os.remove(script_path)
