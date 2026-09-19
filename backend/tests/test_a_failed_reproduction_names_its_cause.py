"""A failed attempt must name its CAUSE and the next action, not just fail.

No network. Nothing is installed by any test here; the one distinction that
needs a real environment fact -- is this name resolvable? -- is made through an
injected probe, which is why the probe is a parameter.

GATE 2 lives in `TestTwoDomains`: the same code path, the same rule table, over
a genomics pipeline in R and a payments service in Node. Those two share no
noun. If it passed on one and failed on the other it would have learned a
domain rather than an operation.
"""
from __future__ import annotations

import importlib.util
import json

import pytest

from app.engines.capabilities import ErrorClass
from app.engines.environment import (
    Dependency, Failure, availability, classify, classify_result, decline_install,
    detect, log_attempt, undeclared_manifests,
)


def absent(_name: str) -> bool:
    return False


def present(_name: str) -> bool:
    return True


# ---------------------------------------------------------------------------
# The seven classes, each from the signal that is supposed to distinguish it
# ---------------------------------------------------------------------------


class TestSevenClasses:
    def test_missing_dependency_when_the_probe_agrees_it_is_absent(self):
        v = classify(
            "Traceback (most recent call last):\n"
            "ModuleNotFoundError: No module named 'ofxparse'",
            probe=absent,
        )
        assert v.failure is Failure.MISSING_DEPENDENCY
        assert v.subject == "ofxparse"
        assert "will not install" in v.next_action

    def test_version_conflict_when_the_module_resolves_but_the_symbol_does_not(self):
        v = classify(
            "ImportError: cannot import name 'interp' from 'scipy'",
            probe=present,
        )
        assert v.failure is Failure.VERSION_CONFLICT
        assert v.rule == "symbol-absent-from-installed-version"
        assert v.subject == "scipy"

    def test_the_probe_is_what_separates_missing_from_conflict(self):
        """Same message, opposite verdicts, decided by the environment alone."""
        text = "AttributeError: module 'toolkit' has no attribute 'solve'"
        assert classify(text, probe=present).failure is Failure.VERSION_CONFLICT
        assert classify(text, probe=absent).failure is Failure.MISSING_DEPENDENCY

    def test_a_pin_that_cannot_be_satisfied_is_not_a_missing_package(self):
        """One sentence, two causes, split by whether a version was pinned.

        "No matching distribution found for X==1.9.0" means the pin is
        unavailable here; without the specifier it means no such package
        exists. Sending an operator to install a package that is already
        published, or to re-pin one that is not, are both wasted afternoons.
        """
        pinned = classify(
            "ERROR: No matching distribution found for torch==1.9.0", probe=absent)
        unknown = classify(
            "ERROR: No matching distribution found for nosuchpkgxyz", probe=absent)
        assert pinned.failure is Failure.VERSION_CONFLICT
        assert pinned.subject == "torch"
        assert unknown.failure is Failure.MISSING_DEPENDENCY
        assert unknown.subject == "nosuchpkgxyz"

    def test_os_incompatible_beats_missing_dependency_for_posix_only_stdlib(self):
        """A package would not fix it, so it must not be reported as missing."""
        v = classify("ModuleNotFoundError: No module named 'fcntl'", probe=absent)
        assert v.failure is Failure.OS_INCOMPATIBLE
        assert "Do not search" in v.next_action

    def test_data_missing_when_the_absent_thing_is_a_path(self):
        v = classify(
            "FileNotFoundError: [Errno 2] No such file or directory: "
            "'inputs/measurements.csv'",
            probe=absent,
        )
        assert v.failure is Failure.DATA_MISSING
        assert v.subject == "inputs/measurements.csv"
        assert "acquisition" in v.next_action

    def test_a_missing_executable_is_a_dependency_not_missing_data(self):
        """Both raise the same exception; only the ordering rule separates them."""
        v = classify("/bin/sh: 1: gfortran: command not found", probe=absent)
        assert v.failure is Failure.MISSING_DEPENDENCY
        assert v.subject == "gfortran"

    def test_command_unclear_when_the_script_never_compiled(self):
        v = classify('  File "run.py", line 3\nSyntaxError: invalid syntax', probe=absent)
        assert v.failure is Failure.COMMAND_UNCLEAR
        assert "do not debug the target" in v.next_action.lower()

    def test_command_unclear_when_the_entry_point_rejected_its_arguments(self):
        v = classify(
            "usage: main.py [-h] --config CONFIG\n"
            "main.py: error: the following arguments are required: --config",
            probe=absent,
        )
        assert v.failure is Failure.COMMAND_UNCLEAR

    def test_runtime_failure_when_the_code_ran_and_broke(self):
        v = classify(
            "Traceback (most recent call last):\n"
            '  File "model.py", line 88, in fit\n'
            "ValueError: shapes (3,4) and (5,6) not aligned",
            probe=absent,
        )
        assert v.failure is Failure.RUNTIME_FAILURE
        assert "do not change the environment" in v.next_action.lower()

    def test_result_mismatch_only_when_a_claim_was_registered(self):
        assert classify("all good", success=True, claim_matched=None) is None
        assert classify("all good", success=True, claim_matched=True) is None
        v = classify("all good", success=True, claim_matched=False)
        assert v.failure is Failure.RESULT_MISMATCH
        assert "adjudicate" in v.next_action

    def test_every_class_carries_a_next_action_and_retry_semantics(self):
        """The charter's rule: every failure has a class AND a next action."""
        samples = [
            ("ModuleNotFoundError: No module named 'zzz'", {}),
            ("ImportError: cannot import name 'q' from 'numpy'", {"probe": present}),
            ("ModuleNotFoundError: No module named 'fcntl'", {}),
            ("FileNotFoundError: No such file or directory: 'a/b.csv'", {}),
            ("SyntaxError: bad", {}),
            ("RuntimeError: boom", {}),
            ("ok", {"success": True, "claim_matched": False}),
        ]
        seen = set()
        for text, kw in samples:
            kw.setdefault("probe", absent)
            v = classify(text, **kw)
            assert v is not None and v.next_action.strip()
            assert v.rule and v.evidence
            assert isinstance(v.retry, ErrorClass)
            seen.add(v.failure)
        assert seen == set(Failure), f"uncovered: {set(Failure) - seen}"


# ---------------------------------------------------------------------------
# GATE 2 -- two domains that share no vocabulary
# ---------------------------------------------------------------------------


class TestTwoDomains:
    """Domain A: a genomics pipeline in R. Domain B: a payments service in Node.

    No shared noun, no shared ecosystem, no shared manifest format, one rule
    table.
    """

    def test_genomics_pipeline_in_r(self, tmp_path):
        (tmp_path / "DESCRIPTION").write_text(
            "Package: alignsuite\n"
            "Depends: R (>= 4.1.0)\n"
            "Imports:\n"
            "    Biostrings (>= 2.60),\n"
            "    GenomicRanges\n",
            encoding="utf-8",
        )
        (tmp_path / "renv.lock").write_text(
            json.dumps({"Packages": {"Rsamtools": {"Version": "2.10.0"}}}),
            encoding="utf-8",
        )
        deps = detect(tmp_path)
        names = {d.name for d in deps}
        assert {"Biostrings", "GenomicRanges", "Rsamtools"} <= names
        assert "R" not in names, "the language is not one of its own packages"
        assert all(d.ecosystem == "r" for d in deps)

        v = classify(
            "Error in library(Biostrings) : there is no package called 'Biostrings'",
            probe=absent,
        )
        assert v.failure is Failure.MISSING_DEPENDENCY
        assert v.subject == "Biostrings"
        assert "pattern-only" in v.rule, "no probe exists for R; it must say so"

    def test_payments_service_in_node(self, tmp_path):
        (tmp_path / "package.json").write_text(
            json.dumps({
                "name": "checkout-api",
                "dependencies": {"stripe": "^12.4.0", "fastify": "4.24.3"},
                "devDependencies": {"vitest": "^1.0.0"},
            }),
            encoding="utf-8",
        )
        deps = detect(tmp_path)
        names = {d.name for d in deps}
        assert {"stripe", "fastify", "vitest"} <= names
        assert all(d.ecosystem == "node" for d in deps)
        assert next(d for d in deps if d.name == "stripe").spec == "^12.4.0"

        v = classify("Error: Cannot find module 'stripe'", probe=absent)
        assert v.failure is Failure.MISSING_DEPENDENCY
        assert v.subject == "stripe"

    def test_the_sharp_distinction_holds_in_two_unrelated_domains(self):
        """Missing-vs-conflict, proved twice on vocabularies with nothing in common."""
        climate = classify(
            "ImportError: cannot import name 'regrid' from 'xarray'", probe=present)
        ledger = classify(
            "ModuleNotFoundError: No module named 'ofxparse'", probe=absent)
        assert climate.failure is Failure.VERSION_CONFLICT
        assert ledger.failure is Failure.MISSING_DEPENDENCY
        assert climate.retry is ErrorClass.RETRYABLE_MODIFIED
        assert ledger.retry is ErrorClass.CAPABILITY_UNAVAILABLE


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------


class TestDetection:
    def test_python_julia_and_system_manifests(self, tmp_path):
        (tmp_path / "requirements.txt").write_text(
            "# comment\n-r other.txt\npandas>=2.0\nscikit-learn==1.3.0\n\n",
            encoding="utf-8")
        (tmp_path / "Project.toml").write_text(
            '[deps]\nPlots = "91a5bcdd"\n\n[compat]\nPlots = "1.38"\n',
            encoding="utf-8")
        (tmp_path / "Dockerfile").write_text(
            "FROM python:3.11\n"
            "RUN apt-get update && apt-get install -y libgeos-dev \\\n"
            "    gdal-bin\n",
            encoding="utf-8")
        deps = detect(tmp_path)
        by_eco = {}
        for d in deps:
            by_eco.setdefault(d.ecosystem, set()).add(d.name)
        assert by_eco["python"] == {"pandas", "scikit-learn"}
        assert by_eco["julia"] == {"Plots"}
        assert by_eco["system"] == {"libgeos-dev", "gdal-bin"}
        assert next(d for d in deps if d.name == "pandas").spec == ">=2.0"

    def test_vendored_manifests_are_not_this_projects_requirements(self, tmp_path):
        (tmp_path / "requirements.txt").write_text("requests\n", encoding="utf-8")
        vendored = tmp_path / "node_modules" / "left-pad"
        vendored.mkdir(parents=True)
        (vendored / "package.json").write_text(
            json.dumps({"dependencies": {"should-not-appear": "1.0.0"}}),
            encoding="utf-8")
        names = {d.name for d in detect(tmp_path)}
        assert names == {"requests"}

    def test_setup_py_is_reported_as_unread_not_as_no_dependencies(self, tmp_path):
        (tmp_path / "setup.py").write_text(
            "from setuptools import setup\nsetup(install_requires=['torch'])\n",
            encoding="utf-8")
        assert detect(tmp_path) == []
        assert undeclared_manifests(tmp_path) == ["setup.py"]

    def test_a_distribution_name_is_not_a_missing_package(self):
        """MEASURED regression: probing only `find_spec` called eight of this
        backend's own installed requirements absent, because a manifest spells
        the DISTRIBUTION ("scikit-learn") and an import spells the MODULE
        ("sklearn"). Reporting those as missing sends an operator installing
        what they already have.
        """
        import importlib.metadata

        # Pick a real installed distribution whose import name differs from it,
        # rather than naming one -- a hardcoded package name would be a fixture.
        mismatched = next(
            (d.metadata["Name"] for d in importlib.metadata.distributions()
             if d.metadata["Name"]
             and importlib.util.find_spec(d.metadata["Name"].replace("-", "_")) is None),
            None,
        )
        if mismatched is None:
            pytest.skip("no installed distribution spells its import name differently")
        got = availability([Dependency("python", mismatched, "", "requirements.txt")])
        assert got[f"python:{mismatched}"] == "present"

    def test_a_missing_toolchain_is_unknown_not_absent(self):
        """'I cannot tell' and 'it is missing' are different facts."""
        got = availability([
            Dependency("r", "somepkg"),
            Dependency("python", "json_this_module_does_not_exist_xyz"),
            Dependency("python", "json"),
        ])
        assert got["r:somepkg"].startswith("unknown")
        assert got["python:json_this_module_does_not_exist_xyz"] == "absent"
        assert got["python:json"] == "present"


# ---------------------------------------------------------------------------
# The boundary, and the log that records it
# ---------------------------------------------------------------------------


class TestDeclinedIsNotFailed:
    def test_a_sandbox_refusal_is_marked_declined(self):
        v = classify(
            "PermissionError: refusing to start a process",
            security_events=["denied-spawn: not the guarded interpreter"],
        )
        assert v.declined is True
        assert v.failure is Failure.COMMAND_UNCLEAR
        assert "do not relax the boundary" in v.next_action.lower()

    def test_an_ordinary_failure_is_not_declined(self):
        assert classify("RuntimeError: boom", probe=absent).declined is False

    def test_declining_an_install_is_logged_as_a_classified_outcome(self, tmp_path):
        dep = Dependency("python", "torch", "==1.9.0", "requirements.txt")
        v = decline_install(tmp_path, dep)
        assert v.declined is True and v.failure is Failure.MISSING_DEPENDENCY
        rows = [json.loads(line)
                for line in (tmp_path / "env_attempts.jsonl").read_text().splitlines()]
        assert len(rows) == 1
        assert rows[0]["action"] == "declined-install"
        assert rows[0]["subject"] == "torch"
        assert rows[0]["declined"] is True
        assert rows[0]["nextAction"]

    def test_the_log_appends_and_never_loses_a_row(self, tmp_path):
        for i in range(3):
            log_attempt(tmp_path, action="classified", subject=f"s{i}")
        lines = (tmp_path / "env_attempts.jsonl").read_text().splitlines()
        assert [json.loads(x)["subject"] for x in lines] == ["s0", "s1", "s2"]

    def test_an_unwritable_log_does_not_fail_the_run_it_describes(self, tmp_path):
        blocker = tmp_path / "wall"
        blocker.write_text("not a directory", encoding="utf-8")
        log_attempt(blocker / "deeper", action="classified", subject="x")


# ---------------------------------------------------------------------------
# Against the real ExecutionResult shape
# ---------------------------------------------------------------------------


class TestAgainstTheSandboxResult:
    def test_a_harness_ceiling_is_not_a_defect_in_the_code(self):
        from app.engines.sandbox import ExecutionResult

        r = ExecutionResult(
            success=False, stdout="", stderr="Timeout exceeded", duration_sec=3.0,
            peak_ram_mb=52.0, artifacts=[],
            error_message="Process timed out after 3 seconds",
        )
        v = classify_result(r, probe=absent)
        assert v.failure is Failure.RUNTIME_FAILURE
        assert v.rule == "resource-ceiling"
        assert "Raise that specific ceiling" in v.next_action

    def test_a_ram_kill_reports_the_ceiling_it_hit(self):
        from app.engines.sandbox import ExecutionResult

        r = ExecutionResult(
            success=False, stdout="", stderr="Memory limit exceeded", duration_sec=1.2,
            peak_ram_mb=192.4, artifacts=[],
            error_message="Process terminated: Peak RAM 192.4 MB exceeded ceiling of 128 MB",
        )
        v = classify_result(r, probe=absent)
        assert v.failure is Failure.RUNTIME_FAILURE
        assert "Peak RAM" in v.evidence

    def test_a_successful_result_with_no_claim_is_not_a_failure(self):
        from app.engines.sandbox import ExecutionResult

        r = ExecutionResult(True, "done", "", 0.5, 50.0, [])
        assert classify_result(r) is None

    def test_diagnostics_on_stdout_are_read_too(self):
        """R and Node put their errors on stdout as readily as on stderr."""
        from app.engines.sandbox import ExecutionResult

        r = ExecutionResult(
            success=False, stdout="Error: Cannot find module 'fastify'", stderr="",
            duration_sec=0.2, peak_ram_mb=40.0, artifacts=[], error_message="",
        )
        v = classify_result(r, probe=absent)
        assert v.failure is Failure.MISSING_DEPENDENCY
        assert v.subject == "fastify"


def test_the_engine_never_installs_anything():
    """The boundary, asserted against the CODE rather than promised in prose.

    Scanned as a syntax tree, not as text: the first version of this test read
    the source verbatim and failed on the module docstring, which explains at
    length why `pip install` is refused. A guard that fires on the sentence
    describing the refusal is a guard nobody keeps.
    """
    import ast
    import inspect

    from app.engines import environment

    tree = ast.parse(inspect.getsource(environment))
    imported, called = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
        elif isinstance(node, ast.Name):
            called.add(node.id)
        elif isinstance(node, ast.Attribute):
            called.add(node.attr)

    assert not ({"subprocess", "venv", "pip", "ensurepip"} & imported), (
        f"this engine must not import a process or installer module: {imported}")
    assert not ({"system", "Popen", "run", "check_call", "check_output", "spawn",
                 "execv", "EnvBuilder", "create"} & called), (
        "this engine must not start a process")


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
