"""Execution sandbox tests.

These lock in the regressions that made the harness non-functional:
  - an unconditional `import matplotlib` in the injected preamble made EVERY
    execution fail with ModuleNotFoundError (even `print(1+1)`),
  - PIPE-based capture deadlocked on any output over the OS pipe buffer,
  - a relative WORKSPACE_ROOT resolved against the child's cwd,
  - peak RAM fell back to a fabricated constant when measurement returned 0.
"""
import sys

import pytest

from app.engines.sandbox import ExecutionSandbox

pytestmark = pytest.mark.slow


def test_trivial_execution_succeeds(temp_workspace):
    """The canary: if this fails, no agent code can run at all."""
    res = ExecutionSandbox(temp_workspace).execute_python("print(1+1)")
    assert res.success is True, f"stderr={res.stderr}"
    assert res.stdout.strip() == "2"


def test_preamble_does_not_require_optional_plotting_dep(temp_workspace, monkeypatch):
    """Execution must not depend on matplotlib being installed."""
    code = (
        "import sys\n"
        "sys.modules['matplotlib'] = None\n"  # simulate absence at import time
        "print('ran anyway')\n"
    )
    res = ExecutionSandbox(temp_workspace).execute_python(code)
    assert res.success is True, f"stderr={res.stderr}"
    assert "ran anyway" in res.stdout


def test_large_stdout_does_not_deadlock(temp_workspace):
    """Output far exceeding the pipe buffer must complete, not time out."""
    res = ExecutionSandbox(temp_workspace).execute_python(
        "for i in range(20000): print('line', i)", max_time_sec=30
    )
    assert res.success is True, f"stderr={res.stderr}"
    assert len(res.stdout) > 100_000
    assert res.duration_sec < 25, "completed only by hitting the timeout"


def test_real_pandas_work(temp_workspace):
    res = ExecutionSandbox(temp_workspace).execute_python(
        "import pandas as pd\n"
        "df = pd.DataFrame({'a':[1,2,3]})\n"
        "print(int(df['a'].sum()))"
    )
    assert res.success is True, f"stderr={res.stderr}"
    assert res.stdout.strip() == "6"


def test_failure_surfaces_traceback(temp_workspace):
    res = ExecutionSandbox(temp_workspace).execute_python("raise ValueError('boom')")
    assert res.success is False
    assert "boom" in res.stderr
    assert res.error_message


def test_timeout_terminates_and_reports(temp_workspace):
    res = ExecutionSandbox(temp_workspace).execute_python(
        "import time; time.sleep(60)", max_time_sec=3
    )
    assert res.success is False
    assert res.duration_sec < 15
    assert "timed out" in (res.error_message or "").lower()


def test_peak_ram_is_measured_not_fabricated(temp_workspace):
    """A constant fallback would surface in the UI as a real reading."""
    res = ExecutionSandbox(temp_workspace).execute_python("print('x')")
    assert res.peak_ram_mb > 0
    assert res.peak_ram_mb != 45.2, "fabricated fallback constant reintroduced"


def test_artifacts_report_only_this_runs_plots(temp_workspace):
    """Two runs must not each claim the other's output."""
    pytest.importorskip("matplotlib")
    sb = ExecutionSandbox(temp_workspace)
    mk = (
        "import matplotlib; matplotlib.use('Agg')\n"
        "import matplotlib.pyplot as plt, os\n"
        "plt.plot([1,2,3])\n"
        "plt.savefig(os.path.join(PLOTS_DIR, {name!r}))\n"
    )
    first = sb.execute_python(mk.format(name="a.png"))
    second = sb.execute_python(mk.format(name="b.png"))
    assert first.success and second.success
    assert any("a.png" in p for p in first.artifacts)
    assert any("b.png" in p for p in second.artifacts)
    assert not any("a.png" in p for p in second.artifacts), "leaked prior run's artifact"


def test_overwritten_plot_is_reported_again(temp_workspace):
    sandbox = ExecutionSandbox(temp_workspace)
    first = sandbox.execute_python("open('plots/chart.png', 'wb').write(b'first')")
    second = sandbox.execute_python("open('plots/chart.png', 'wb').write(b'other')")
    assert first.success and second.success
    assert first.artifacts == ["plots/chart.png"]
    assert second.artifacts == ["plots/chart.png"]


def test_unicode_stdout_survives(temp_workspace):
    """Windows cp1252 would otherwise kill the child on non-ASCII output."""
    res = ExecutionSandbox(temp_workspace).execute_python("print('h\\u00e9llo \\u2713')")
    assert res.success is True, f"stderr={res.stderr}"
    assert "llo" in res.stdout


def test_workspace_path_is_absolute():
    """A relative root resolves against the child's cwd and silently misdirects IO."""
    from app.config import settings

    assert settings.WORKSPACE_ROOT.is_absolute()
