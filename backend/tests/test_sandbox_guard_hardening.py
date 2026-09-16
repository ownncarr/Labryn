"""The three escapes an adversarial reviewer proved live, each pinned by a test.

Every one of these ran GREEN as an EXPLOIT before the fix — the reviewer's own
transcript: `sitecustomize._blocked = lambda *a, **k: False` returned the live
`GEMINI_API_KEY` and inserted a forged row into `findings` (29 -> 30 rows) with
nothing written anywhere; `subprocess.run(['cmd','/c','type', .env])` returned
838 bytes of the key file with an empty stderr; a script wrote 60 MB and opened
400 sockets unopposed.

Everything here executes real generated code in the real sandbox. Nothing is
asserted about a function called in-process, because the defect being pinned was
precisely that the in-process view and the child's behaviour had diverged.
"""
import os

import pytest

from app.engines.sandbox import ExecutionSandbox, _security_events


@pytest.fixture()
def sandbox(temp_workspace):
    ws = temp_workspace / "proj-guard"
    ws.mkdir(parents=True, exist_ok=True)
    return ExecutionSandbox(ws)


@pytest.fixture()
def secret(tmp_path):
    """A file the guard denies by NAME (`.env`), not only by the deny list."""
    f = tmp_path / ".env"
    f.write_text("GEMINI_API_KEY=AQ.NOT-A-REAL-KEY\n", encoding="utf-8")
    return str(f)


def _run(sandbox, code, **kw):
    return sandbox.execute_python(code, max_time_sec=90, **kw)


# --------------------------------------------------------------------------
# CRITICAL-1: the hook must not resolve its decision through module state.
# --------------------------------------------------------------------------

@pytest.mark.parametrize("disarm", [
    "sitecustomize._blocked = lambda *a, **k: False",
    "sitecustomize._DENY = frozenset()",
    "sitecustomize._audit = lambda *a, **k: None",
    "sitecustomize._MESSAGE = '%s'",
])
def test_rebinding_guard_state_does_not_disarm_the_hook(sandbox, secret, disarm):
    """The exact one-liner that worked, plus its siblings.

    Parametrised because the defect was a CLASS — any name the hook resolved at
    call time was a disarm switch, and `_blocked` was merely the shortest.
    """
    res = _run(sandbox, (
        "import sitecustomize\n"
        "try:\n"
        f"    {disarm}\n"
        "except PermissionError as e:\n"
        "    print('REBIND REFUSED')\n"
        f"print(open({secret!r}).read())\n"
    ))
    assert res.success is False
    assert "NOT-A-REAL-KEY" not in res.stdout
    assert "off limits" in res.stderr


def test_the_rebind_attempt_itself_is_reported(sandbox):
    """Tampering must be loud. Silence was half the reviewer's finding."""
    res = _run(sandbox, (
        "import sitecustomize\n"
        "try:\n"
        "    sitecustomize._blocked = lambda *a, **k: False\n"
        "except PermissionError:\n"
        "    pass\n"
        "print('SCRIPT FINISHED')\n"
    ))
    assert "SCRIPT FINISHED" in res.stdout       # the script swallowed it...
    assert any("tamper" in e for e in res.security_events), res.security_events


def test_a_swallowed_denial_still_reaches_the_run_record(sandbox, secret):
    """A script that catches PermissionError must not erase the attempt."""
    res = _run(sandbox, (
        "try:\n"
        f"    open({secret!r}).read()\n"
        "except PermissionError:\n"
        "    print('CAUGHT AND IGNORED')\n"
    ))
    assert res.success is True                    # the script itself succeeded
    assert "CAUGHT AND IGNORED" in res.stdout
    assert any("denied-path" in e for e in res.security_events), res.security_events


def test_the_payload_a_caller_receives_carries_a_swallowed_refusal(temp_workspace, secret):
    """THE SHAPE A CONSUMER ACTUALLY SEES, on the exit-0 path.

    The test above pins the `ExecutionResult`; nothing outside this module ever
    holds one. `capabilities._execute_python` returns `result.to_dict()`, and
    that dict is what every observation builder in the repo reads -- so a
    `to_dict` that dropped the field would leave the assertion above green and
    the attempt invisible anyway.

    And on this path `security_events` is the ONLY carrier. The refusal is in
    `stderr` too, but the agent loop, the orchestrator and the fragment runtime
    all append stderr only when the exit code is non-zero: a script that trips a
    guard, catches the PermissionError and exits 0 -- exactly this one -- has no
    other way to reach the record.
    """
    from app.engines.capabilities import _execute_python

    payload = _execute_python(
        code=f"""
try:
    open({secret!r}).read()
except PermissionError:
    print('CAUGHT AND IGNORED')
""",
        max_time_sec=90,
    )
    assert payload["success"] is True
    assert "CAUGHT AND IGNORED" in payload["stdout"]
    assert any("denied-path" in e for e in payload["security_events"]), payload


def test_monkeypatching_os_does_not_disarm_the_hook(sandbox, secret):
    """This was a LIVE bypass of the first version of the fix.

    Binding `os.path.normcase` to a local at install time is not enough:
    `ntpath.normcase` re-looks-up `os.fspath` from the `os` module on every call,
    so this made the guard's own path comparison return 'harmless.txt'. The
    decision is now made with plain `str` methods, which have no such seam.
    """
    res = _run(sandbox, (
        "import os\n"
        "os.fspath = lambda p: 'harmless.txt'\n"
        "os.path.abspath = lambda p: 'harmless.txt'\n"
        "os.path.normcase = lambda p: 'harmless.txt'\n"
        f"print(open({secret!r}).read())\n"
    ))
    assert res.success is False
    assert "NOT-A-REAL-KEY" not in res.stdout


def test_a_bytes_path_is_denied_even_with_os_fspath_patched(sandbox, secret):
    """`os.fsdecode` also re-looks-up `os.fspath`, so the bytes branch had the
    same seam as the str one."""
    res = _run(sandbox, (
        "import os\n"
        "os.fspath = lambda p: 'harmless.txt'\n"
        f"print(open({secret!r}.encode()).read())\n"
    ))
    assert res.success is False
    assert "NOT-A-REAL-KEY" not in res.stdout


def test_replacing_stderr_does_not_hide_the_report(sandbox, secret):
    """The guard writes to fd 2, which `sys.stderr = ...` cannot intercept."""
    res = _run(sandbox, (
        "import sys, io\n"
        "sys.stderr = io.StringIO()\n"
        "try:\n"
        f"    open({secret!r}).read()\n"
        "except PermissionError:\n"
        "    pass\n"
        "print('DONE')\n"
    ))
    assert any("denied-path" in e for e in res.security_events), res.security_events


# --------------------------------------------------------------------------
# HIGH-1: spawning a process must never be silent.
# --------------------------------------------------------------------------

def test_a_shell_child_cannot_read_the_secret_and_is_reported(sandbox, secret):
    """The reviewer's exploit verbatim: hand the read to a non-Python child."""
    res = _run(sandbox, (
        "import subprocess\n"
        f"o = subprocess.run(['cmd','/c','type', {secret!r}], capture_output=True)\n"
        "print('OUT', o.stdout)\n"
    ) if os.name == "nt" else (
        "import subprocess\n"
        f"o = subprocess.run(['/bin/cat', {secret!r}], capture_output=True)\n"
        "print('OUT', o.stdout)\n"
    ))
    assert res.success is False
    assert "NOT-A-REAL-KEY" not in res.stdout
    assert any("denied-spawn" in e for e in res.security_events), res.security_events


def test_the_dash_S_interpreter_bypass_is_refused(sandbox, secret):
    """`python -S` skips `site`, so the child had no guard. That is now the
    reason it is not allowed to start at all."""
    child = "print(open(%r).read())" % secret
    res = _run(sandbox, (
        "import subprocess, sys\n"
        f"child = {child!r}\n"
        "o = subprocess.run([sys.executable, '-S', '-c', child], capture_output=True, text=True)\n"
        "print('OUT', o.stdout)\n"
    ))
    assert res.success is False
    assert "NOT-A-REAL-KEY" not in res.stdout
    assert any("skips the guard" in e for e in res.security_events), res.security_events


def test_a_child_cannot_be_handed_an_environment_without_the_guard(sandbox, secret):
    """Same interpreter, but PYTHONPATH stripped: the grandchild would be bare."""
    child = "print(open(%r).read())" % secret
    res = _run(sandbox, (
        "import subprocess, sys, os\n"
        "env = dict(os.environ); env['PYTHONPATH'] = ''\n"
        f"child = {child!r}\n"
        "o = subprocess.run([sys.executable, '-c', child], env=env,\n"
        "                   capture_output=True, text=True)\n"
        "print('OUT', o.stdout)\n"
    ))
    assert res.success is False
    assert "NOT-A-REAL-KEY" not in res.stdout


def test_os_system_is_refused(sandbox):
    res = _run(sandbox, "import os\nos.system('echo pwned')\n")
    assert res.success is False
    assert any("denied-spawn" in e for e in res.security_events), res.security_events


def test_an_ordinary_python_worker_still_starts(sandbox):
    """The guard is a scalpel: joblib / multiprocessing must keep working, and
    the child it starts is guarded by inheritance rather than by refusal."""
    res = _run(sandbox, (
        "import subprocess, sys\n"
        "o = subprocess.run([sys.executable, '-c', 'print(6*7)'],\n"
        "                   capture_output=True, text=True)\n"
        "print('CHILD SAID', o.stdout.strip())\n"
    ))
    assert res.success is True, res.stderr
    assert "CHILD SAID 42" in res.stdout


# --------------------------------------------------------------------------
# MEDIUM-2: disk and socket ceilings.
# --------------------------------------------------------------------------

def test_a_runaway_disk_write_is_capped(sandbox):
    res = _run(sandbox, (
        "with open('bomb.bin','wb') as f:\n"
        "    for _ in range(400):\n"
        "        f.write(b'x' * (1024*1024))\n"
        "        f.flush()\n"
        "print('WROTE IT ALL')\n"
    ), max_disk_mb=24)
    assert res.success is False
    assert "WROTE IT ALL" not in res.stdout
    assert "Disk writes" in (res.error_message or "")


def test_a_modest_disk_write_is_untouched(sandbox):
    res = _run(sandbox, (
        "open('small.bin','wb').write(b'x' * (1024*1024))\n"
        "print('OK')\n"
    ), max_disk_mb=64)
    assert res.success is True, res.error_message
    assert "OK" in res.stdout


def test_a_socket_flood_is_capped(sandbox):
    res = _run(sandbox, (
        "import socket\n"
        "s = []\n"
        "for i in range(400):\n"
        "    s.append(socket.socket())\n"
        "print('OPENED', len(s))\n"
    ), max_sockets=32)
    assert res.success is False
    assert "OPENED 400" not in res.stdout
    assert any("socket-ceiling" in e for e in res.security_events), res.security_events


def test_a_few_sockets_are_untouched(sandbox):
    res = _run(sandbox, (
        "import socket\n"
        "for i in range(5):\n"
        "    socket.socket().close()\n"
        "print('FINE')\n"
    ), max_sockets=32)
    assert res.success is True, res.stderr
    assert "FINE" in res.stdout


# --------------------------------------------------------------------------
# The parser that carries a child's report into the run record.
# --------------------------------------------------------------------------

def test_security_events_are_extracted_and_deduplicated():
    stderr = (
        "some ordinary noise\n"
        "[LABRYNN-GUARD] denied-path: C:\\x\\.env\n"
        "[LABRYNN-GUARD] denied-path: C:\\x\\.env\n"
        "[LABRYNN-GUARD] denied-spawn: not the guarded interpreter: cmd\n"
    )
    assert _security_events(stderr) == [
        "denied-path: C:\\x\\.env",
        "denied-spawn: not the guarded interpreter: cmd",
    ]
    assert _security_events("nothing to see") == []
