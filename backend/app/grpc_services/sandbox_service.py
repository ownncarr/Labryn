import asyncio
import logging
import os
import platform
import sys
import time
import psutil
import grpc

from app.engines.sandbox import ExecutionSandbox
from app.grpc_gen.labrynn.common.v1 import common_pb2
from app.grpc_gen.labrynn.sandbox.v1 import sandbox_pb2, sandbox_pb2_grpc


class SandboxGrpcService(sandbox_pb2_grpc.SandboxServiceServicer):
    """gRPC Service implementation of the Labrynn Execution Sandbox."""

    def __init__(self):
        self.sandbox = ExecutionSandbox()

    async def ExecuteCode(self, request: sandbox_pb2.ExecuteCodeRequest, context) -> sandbox_pb2.ExecuteCodeResponse:
        max_time = request.limits.timeout_sec if request.limits.timeout_sec > 0 else 30
        max_ram = request.limits.max_ram_mb if request.limits.max_ram_mb > 0 else 1024

        # Run in thread pool to avoid blocking async event loop
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(
            None,
            lambda: self.sandbox.execute_python(
                code=request.code,
                dataset_path=request.dataset_path or None,
                max_time_sec=max_time,
                max_ram_mb=max_ram,
            ),
        )

        return sandbox_pb2.ExecuteCodeResponse(
            execution_id=request.execution_id or f"exec-{int(time.time()*1000)}",
            success=result.success,
            stdout=result.stdout,
            stderr=result.stderr,
            usage=common_pb2.ResourceUsage(
                peak_ram_mb=result.peak_ram_mb,
                duration_sec=result.duration_sec,
                cpu_pct=0.0,
            ),
            generated_artifacts=result.artifacts,
            error_message=result.error_message or "",
        )

    async def StreamExecution(self, request: sandbox_pb2.ExecuteCodeRequest, context):
        """Chunks a COMPLETED execution's output. Not live, and no longer pretending.

        What this used to claim, in this docstring, was "real-time stdout,
        stderr and memory telemetry chunks DURING code execution". What it did
        was await the entire run, then replay the captured stdout one line at a
        time with `await asyncio.sleep(0.005)` between lines to simulate
        progress, stamping the FINAL peak RAM on every "live" reading and
        emitting "Spawning execution subprocess..." before anything was spawned.
        Three fabrications in forty lines, in a codebase whose rule is NEVER
        PRESENT AN ESTIMATE AS A MEASUREMENT.

        The fake sleep and the fabricated per-chunk RAM are gone. Chunking is
        still post-hoc, and every chunk now says so: `current_ram_mb` is 0.0 on
        output chunks because no per-line reading exists, and the one real
        measurement — the peak — is reported once, on the final METRIC chunk,
        which is the only place it is true.

        Genuinely live telemetry is available and thrown away: `ExecutionSandbox`
        samples RAM every 50 ms in its own poll loop. Streaming for real needs a
        callback parameter on `execute_python` so this service can forward each
        sample as it is taken. That parameter does not exist yet.
        """
        exec_id = request.execution_id or f"exec-{int(time.time()*1000)}"

        # 1. Heartbeat: this is what is TRUE at this point — the request was
        #    accepted. Nothing has been spawned yet.
        yield sandbox_pb2.ExecutionChunk(
            execution_id=exec_id,
            chunk_type=sandbox_pb2.ChunkType.CHUNK_TYPE_HEARTBEAT,
            payload=(
                "Execution accepted. Output is chunked after the run completes; "
                "this stream does not report progress while it is running."
            ),
            timestamp_ms=int(time.time() * 1000),
            current_ram_mb=0.0,
        )

        # 2. Execute code in background thread
        loop = asyncio.get_running_loop()
        max_time = request.limits.timeout_sec if request.limits.timeout_sec > 0 else 30
        max_ram = request.limits.max_ram_mb if request.limits.max_ram_mb > 0 else 1024

        result = await loop.run_in_executor(
            None,
            lambda: self.sandbox.execute_python(
                code=request.code,
                dataset_path=request.dataset_path or None,
                max_time_sec=max_time,
                max_ram_mb=max_ram,
            ),
        )

        # 3. Stream stdout line chunks. current_ram_mb=0.0: there is no per-line
        #    reading, and the final peak stamped on every line was a measurement
        #    of one moment presented as a measurement of every moment.
        if result.stdout:
            for line in result.stdout.splitlines():
                yield sandbox_pb2.ExecutionChunk(
                    execution_id=exec_id,
                    chunk_type=sandbox_pb2.ChunkType.CHUNK_TYPE_STDOUT,
                    payload=line,
                    timestamp_ms=int(time.time() * 1000),
                    current_ram_mb=0.0,
                )

        # 4. Stream stderr line chunks if any
        if result.stderr:
            for line in result.stderr.splitlines():
                yield sandbox_pb2.ExecutionChunk(
                    execution_id=exec_id,
                    chunk_type=sandbox_pb2.ChunkType.CHUNK_TYPE_STDERR,
                    payload=line,
                    timestamp_ms=int(time.time() * 1000),
                    current_ram_mb=0.0,
                )

        # 5. Stream final metric summary
        yield sandbox_pb2.ExecutionChunk(
            execution_id=exec_id,
            chunk_type=sandbox_pb2.ChunkType.CHUNK_TYPE_METRIC,
            payload=f"Duration: {result.duration_sec:.2f}s | Peak RAM: {result.peak_ram_mb:.1f}MB | Artifacts: {len(result.artifacts)}",
            timestamp_ms=int(time.time() * 1000),
            current_ram_mb=result.peak_ram_mb,
        )

    async def InspectEnvironment(self, request: sandbox_pb2.InspectRequest, context) -> sandbox_pb2.EnvironmentInfoResponse:
        mem = psutil.virtual_memory()
        cpu_count = psutil.cpu_count(logical=True) or 1
        
        packages = []
        if request.include_packages:
            try:
                import importlib.metadata
                packages = [f"{dist.metadata['Name']}=={dist.version}" for dist in list(importlib.metadata.distributions())[:50]]
            except Exception:
                # An empty list, not a guess. This branch used to return
                # ["pandas", "numpy", "scikit-learn"] in the `installed_packages`
                # field of an EnvironmentInfoResponse — three package names the
                # process never looked for, presented as a measurement of what is
                # installed, on the exact failure path where it could not know.
                logging.getLogger("labrynn.grpc.sandbox").warning(
                    "Could not enumerate installed packages", exc_info=True
                )
                packages = []

        return sandbox_pb2.EnvironmentInfoResponse(
            python_version=sys.version.split()[0],
            platform=platform.platform(),
            total_ram_mb=int(mem.total / (1024 * 1024)),
            cpu_count=cpu_count,
            installed_packages=packages,
            # Not measured. There is no GPU probe in this process, so this is a
            # statement about what the sandbox WILL USE, which is the CPU.
            gpu_available=False,
            gpu_device_name="CPU Execution Mode (no GPU probe was performed)",
        )

    async def ResetSandbox(self, request: sandbox_pb2.ResetRequest, context) -> sandbox_pb2.ResetResponse:
        plots_dir = self.sandbox.workspace_path / "plots"
        removed = 0
        if plots_dir.exists() and request.purge_artifacts:
            for f in plots_dir.glob("*.*"):
                try:
                    f.unlink()
                    removed += 1
                except Exception:
                    pass
        return sandbox_pb2.ResetResponse(
            success=True,
            message=f"Sandbox reset completed. {removed} artifacts purged.",
            files_removed_count=removed,
        )
