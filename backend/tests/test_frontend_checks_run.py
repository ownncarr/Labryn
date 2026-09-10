"""The frontend's own guards, actually executed.

`frontend/lib/` carries four `*.check.ts` files. They are real tests — the SSE
one installs a fake `EventSource` and sweeps every event name the backend
emits, including one nobody has added yet, to prove redaction happens BEFORE
dispatch. All four passed when this file was written.

Nothing ran them. There is no npm script, no CI step, no pytest reference —
`grep -rn "check.ts"` across the repo found only an editor cache. Four guards
sitting on disk being green at nobody.

That is the same fault as the focus-ring exemption keyed to a class the markup
does not use, and as a comment citing a test that does not exist: it reads as
coverage and is absent. So they run here, in the suite that does run.

Discovery is by glob, not by a list. A list would be a fifth enumeration to
drift — a new `*.check.ts` is picked up with no edit here, and the count guard
below fails if the directory is ever emptied by accident.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
CHECKS = sorted(FRONTEND.glob("lib/*.check.ts"))


def _node() -> str:
    exe = shutil.which("node")
    if not exe:
        pytest.skip("node is not on PATH")
    return exe


def test_the_checks_are_still_there():
    """If this drops to zero the parametrised test below silently passes by
    running nothing — the vacuous-verification fault, which has bitten this
    codebase before (a moat test that searched 0 files)."""
    assert len(CHECKS) >= 4, f"expected the frontend's check files, found {CHECKS}"


@pytest.mark.parametrize("check", CHECKS, ids=lambda p: p.name)
def test_a_frontend_check_passes(check: Path):
    """Node >= 22 strips the types itself, so these run with no build step."""
    proc = subprocess.run(
        [_node(), str(check)],
        cwd=str(FRONTEND),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, (
        f"{check.name} failed\n--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}"
    )
