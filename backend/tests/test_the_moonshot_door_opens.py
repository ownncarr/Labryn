"""The human-driven door runs PAST the candidate section.

WHY THIS TEST EXISTS. `scripts/moonshot_run.py` is the only door into
`baselines.search()` -- `app/engines/baselines.py` has no importer inside
`app/` on purpose, because a model that supplies its own baselines supplies
its own bar. So the door is the whole reachable surface of the engine.

It raised `AttributeError: 'Check' object has no attribute 'ok'` on EVERY
problem file that defined CANDIDATES. `baselines.Check` has never had an
`ok`; the field is `passed`. Which means the promotion half of the script --
the part that decides whether anything beat the baselines, the part the
engine exists for -- had never once been executed. Not "was broken by a
refactor": never ran. The dead-ends section above it ran fine, which is
exactly why nobody noticed.

A test that only imports the module would still pass today. This one drives
the script the way a person does, on a problem file with a candidate in it,
and asserts on what reaches stdout -- because the defect was in a print.
"""
from __future__ import annotations

import pathlib
import subprocess
import sys

import pytest

BACKEND = pathlib.Path(__file__).resolve().parents[1]
DOOR = BACKEND / "scripts" / "moonshot_run.py"

# Two domains sharing no vocabulary, neither of them scheduling. The engine's
# one persistent temptation is to be a job-shop solver with extra steps; a
# single-domain proof here would not notice.
PROBLEM = '''
import sys
sys.path.insert(0, {backend!r})
from app.engines.baselines import Approach, Goal, Instance, Outcome, {sense}

def _run_a(p):
    return Outcome(score=float(sum(p)))

def _run_b(p):
    return Outcome(score=float(sum(sorted(p)[:3])))

def _better(p):
    return Outcome(score=float(sum(sorted(p)[:2])) {tweak})

GOAL = Goal(question={question!r}, sense={sense})
APPROACHES = [
    Approach("take-them-as-they-come", ("no reordering",), _run_a,
             source="what is done today"),
    Approach("three-at-a-time", ("sort", "take the first three"), _run_b,
             source="stated so it can be refuted"),
]
INSTANCES = [Instance(id={label!r} + "-%02d" % i,
                      payload=tuple((i * 7 + k * 13) % 29 + 1 for k in range(6)),
                      regime=("light", "heavy")[i % 2])
             for i in range(12)]
CANDIDATES = [
    Approach("two-at-a-time", ("sort", "take the first two"), _better,
             source=""),
]
'''

DOMAINS = [
    pytest.param("MIN", "chandlery", "least tallow per dipped taper",
                 "", id="chandlery"),
    pytest.param("MAX", "saltern", "most dry salt per flooded pan",
                 "* -1.0", id="saltern"),
]


def _write(tmp_path: pathlib.Path, sense: str, label: str, question: str,
           tweak: str) -> pathlib.Path:
    p = tmp_path / f"{label}_problem.py"
    p.write_text(PROBLEM.format(backend=str(BACKEND), sense=sense, label=label,
                                question=question, tweak=tweak),
                 encoding="utf-8")
    return p


def _drive(problem: pathlib.Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(DOOR), str(problem), "--repeats", "2"],
        capture_output=True, text=True, cwd=str(BACKEND), timeout=300)


@pytest.mark.parametrize("sense,label,question,tweak", DOMAINS)
def test_the_door_reaches_a_promotion_verdict(tmp_path, sense, label, question,
                                              tweak):
    """The failure was AttributeError on the first candidate. Assert on the
    exit code AND on the verdict line, because a script that exits 0 having
    printed nothing about the candidate is the same bug wearing a hat."""
    done = _drive(_write(tmp_path, sense, label, question, tweak))
    assert done.returncode == 0, (
        "the door did not survive its own candidate section:\n" + done.stderr)
    assert "AttributeError" not in done.stderr
    assert "candidate    : two-at-a-time" in done.stdout
    assert "PROMOTED    :" in done.stdout, (
        "the door printed the candidate's heading and then never said whether "
        "it was promoted, which is the only question the engine answers")
    assert "promoted     :" in done.stdout


@pytest.mark.parametrize("sense,label,question,tweak", DOMAINS)
def test_every_check_prints_its_name_and_its_reason(tmp_path, sense, label,
                                                    question, tweak):
    """`{check}` printed a dataclass repr. A gate whose reasons are unreadable
    is a gate nobody audits, and the reasons are the evidence -- `promote()`
    files a noise floor, a held-out count and a margin, and all three have to
    survive the trip to a reader. This is the disclosure boundary in its
    smallest form: the engine was right and the fact died in the print."""
    done = _drive(_write(tmp_path, sense, label, question, tweak))
    assert done.returncode == 0, done.stderr
    checks = [ln for ln in done.stdout.splitlines()
              if ln.strip().startswith(("[pass]", "[FAIL]"))]
    assert len(checks) >= 4, f"only {len(checks)} checks reached stdout"
    assert not [ln for ln in checks if "Check(" in ln], (
        "a check printed its dataclass repr instead of its name and detail")
    for line in checks:
        assert ": " in line.split("] ", 1)[1], f"no reason printed: {line}"
    # The margin is the number the whole promotion turns on.
    assert any("noise floor" in ln for ln in checks)
    assert any("held-out" in ln or "held out" in ln for ln in checks)


@pytest.mark.parametrize("sense,label,question,tweak", DOMAINS)
def test_a_dead_end_prints_its_reason_not_its_repr(tmp_path, sense, label,
                                                   question, tweak):
    """`DeadEnd.why` is documented as the load-bearing field -- moonshot's
    moves operate on WHY things failed, not on the list of what failed."""
    done = _drive(_write(tmp_path, sense, label, question, tweak))
    assert done.returncode == 0, done.stderr
    body = done.stdout.split("dead ends", 1)[1].split("candidate", 1)[0]
    assert "DeadEnd(" not in body, "a dead end printed its dataclass repr"
    assert "evaluated and beaten" in body or "no dead ends" in body.lower() \
        or body.strip().splitlines()[0].strip().endswith("0")


def test_the_door_still_refuses_a_problem_file_that_names_no_bar(tmp_path):
    """The refusal is the reason the door is a door. Fixing the crash must not
    have softened it: a file with no APPROACHES has no bar, and inferring one
    is exactly what the engine may never do."""
    p = tmp_path / "barless.py"
    p.write_text("GOAL = None\nINSTANCES = []\n", encoding="utf-8")
    done = _drive(p)
    assert done.returncode != 0
    assert "APPROACHES" in (done.stdout + done.stderr)
