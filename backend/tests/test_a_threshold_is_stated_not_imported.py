"""A test may not build its own input out of the number it is testing.

THE BUG CLASS, MEASURED. `_PAGES_BEFORE_A_SCRIPT` was set to **1** and all 13
tests in `test_paging_a_file_a_script_could_query.py` passed in 0.14 s. Set to
10**9, they did not fail — they HUNG, building a billion `Step` objects. The
constant was untested at every value it could hold, including the two that
break the product, and it had a carefully argued docstring defending the value
`3` that nothing checked.

The mechanism, and it is the only thing worth generalising here:

    def _pages(loop, path, n):
        loop.state.steps_so_far = [_read(i, path) for i in range(n)]

    _pages(loop, path, _PAGES_BEFORE_A_SCRIPT)      # the INPUT moves
    assert str(_PAGES_BEFORE_A_SCRIPT) in said      # the EXPECTATION moves

Both sides read the implementation, so the test asserts the implementation back
to itself and no value of the constant can be wrong. A second instance was
sitting in `test_step_budget.py` — `note = "N" * (MAX_OBSERVATION_CHARS // 2)`
against `"x" * MAX_OBSERVATION_CHARS`, which at a cap of 1 asserts that the
empty string is present in a string.

WHAT THIS KILLS
---------------
*Mutant:* a threshold constant set to any other value, in any module, where the
test covering it derived its fixture size from that same constant. It is the
generalisation of the `_PAGES_BEFORE_A_SCRIPT` survivor, and it is the reason
to write a meta-check rather than to fix that one file and move on — the class
recurs every time someone tests a new threshold the obvious way.

THE RULE, AND THE TWO EXEMPTIONS, WHICH ARE MECHANICAL RATHER THAN A LIST
-------------------------------------------------------------------------
A test module that uses a threshold identifier **positionally or in arithmetic,
outside an assertion** is sizing its fixtures from it. That module must also
write the threshold's current value down somewhere, so that changing the
constant makes something red instead of making everything follow.

  1. **Inside an `assert`, it is fine.** `assert 0 < MAX_GATE_REFUSALS <=
     MAX_STEPS // 4` relates two constants to each other. That is a genuine
     invariant, it is not a fixture, and writing digits there would make it
     worse.
  2. **As a keyword-argument value, it is fine.** `AgentLoop(max_steps=
     MAX_STEPS)` and `restated(..., cap=MAX_OBSERVATION_CHARS)` HAND the value
     to the code under test, which means the code is not reading it behind the
     test's back and the test controls the number it is asserting about.

An allowlist is deliberately not offered. If a module trips this, it either
writes the number down — one line — or it has the defect.

This is crude, and it is the signal that was missing. It cannot tell a good
test from a bad one; it can tell a test that CANNOT FAIL when the constant
changes from one that can, which is the only distinction the survivor needed.
"""

import ast
import pathlib
import re

APP = pathlib.Path(__file__).resolve().parents[1] / "app"
TESTS = pathlib.Path(__file__).resolve().parent

#: Which module-level integers count as a threshold. Matched on the NAME,
#: because a threshold is a number somebody argued for, and in this codebase
#: they are all spelled this way. A name-based rule is honest about its reach:
#: it will miss a threshold called `_SETTLE_AFTER`, and the fix for that is to
#: add the word here rather than to pretend the rule is complete.
_THRESHOLD_NAME = re.compile(r"(?:^|_)(MAX|MIN|PAGES|LIMIT|THRESHOLD)(?:_|$)")

#: Where thresholds that shape agent behaviour live. Scanning every module in
#: `app/` would drag in constants nothing tests and turn this into noise.
_SOURCES = ("engines/agent_loop.py",)


def _thresholds(path: pathlib.Path) -> dict[str, int]:
    """Module-level `NAME = <int>` assignments whose name reads as a threshold."""
    found = {}
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, int)
                and not isinstance(node.value.value, bool)
                and _THRESHOLD_NAME.search(node.targets[0].id)):
            found[node.targets[0].id] = node.value.value
    return found


class _SizedFromTheConstant(ast.NodeVisitor):
    """Uses of a threshold name that are neither an assertion nor a keyword."""

    def __init__(self, names):
        self.names = names
        self.hits: list[tuple[str, int]] = []
        self._asserting = 0
        self._keyword = 0

    def visit_Assert(self, node):
        self._asserting += 1
        self.generic_visit(node)
        self._asserting -= 1

    def visit_keyword(self, node):
        self._keyword += 1
        self.generic_visit(node)
        self._keyword -= 1

    def visit_Name(self, node):
        if node.id in self.names and not self._asserting and not self._keyword:
            self.hits.append((node.id, node.lineno))
        self.generic_visit(node)


def _writes_the_number(src: str, value: int) -> bool:
    """Does the module state this value as a literal anywhere?

    Thousands separators count, in source (`50_000`) and in prose (`28,600`),
    because a docstring that names the number is a reader's anchor even if it
    is not an assertion. The lookarounds keep `3` from matching `13`, `0.3` or
    `x3`.
    """
    body = r"(?<![\w.,])" + r"[_,]?".join(str(value)) + r"(?![\w.,])"
    return re.search(body, src) is not None


def test_no_test_module_sizes_its_fixtures_from_the_threshold_it_tests():
    thresholds: dict[str, int] = {}
    for rel in _SOURCES:
        thresholds.update(_thresholds(APP / rel))
    assert thresholds, "premise: no thresholds were found to check at all"

    offences = []
    for path in sorted(TESTS.glob("test_*.py")):
        src = path.read_text(encoding="utf-8")
        present = {n for n in thresholds if n in src}
        if not present:
            continue
        visitor = _SizedFromTheConstant(present)
        visitor.visit(ast.parse(src))
        for name, line in visitor.hits:
            if not _writes_the_number(src, thresholds[name]):
                offences.append(
                    f"  {path.name}:{line}  uses {name} (={thresholds[name]}) to "
                    f"size a fixture, and never writes {thresholds[name]} down")

    assert not offences, (
        "These tests move with the constant they are testing, so no value of it "
        "can ever be wrong:\n" + "\n".join(sorted(set(offences)))
        + "\n\nWrite the number as a literal where the fixture is built, and "
        "keep ONE reference to the identifier as a premise check "
        "(`assert THE_CONSTANT == 3`). Then changing the constant fails that "
        "one line loudly instead of silently rewriting every expectation."
    )


# ---------------------------------------------------------------------------
# Controls. This check finds nothing today, so it must be shown to be capable
# of finding something, and of not finding the two shapes that are correct.
# ---------------------------------------------------------------------------
def _offences(src: str, names: dict[str, int]) -> list[tuple[str, int]]:
    visitor = _SizedFromTheConstant(set(names))
    visitor.visit(ast.parse(src))
    return [h for h in visitor.hits if not _writes_the_number(src, names[h[0]])]


def test_it_catches_the_shape_that_let_the_survivor_through():
    """The positive control, transcribed from the real file before the fix."""
    src = (
        "from app.engines.agent_loop import _PAGES_BEFORE_A_SCRIPT\n"
        "def _pages(loop, path, n):\n"
        "    loop.state.steps_so_far = [_read(i, path) for i in range(n)]\n"
        "def test_it_fires(loop):\n"
        "    _pages(loop, 'data/orders.json', _PAGES_BEFORE_A_SCRIPT)\n"
        "    assert str(_PAGES_BEFORE_A_SCRIPT) in loop._paging('x')\n"
    )
    assert [h[0] for h in _offences(src, {"_PAGES_BEFORE_A_SCRIPT": 3})] == [
        "_PAGES_BEFORE_A_SCRIPT"]


def test_writing_the_number_down_is_enough_to_clear_it():
    """NON-VACUITY: the check must be satisfiable, and by the cheap fix.

    Without this, "flag everything" passes the control above and the rule is
    unactionable.
    """
    src = (
        "from app.engines.agent_loop import _PAGES_BEFORE_A_SCRIPT\n"
        "PAGES = 3\n"
        "def test_premise():\n"
        "    assert _PAGES_BEFORE_A_SCRIPT == PAGES\n"
        "def test_it_fires(loop):\n"
        "    _pages(loop, 'data/orders.json', 3)\n"
    )
    assert _offences(src, {"_PAGES_BEFORE_A_SCRIPT": 3}) == []


def test_relating_two_constants_inside_an_assert_is_not_an_offence():
    """Exemption 1, and it is a real test in this suite.

    `test_finish_gate.py` asserts the gate cannot eat a quarter of the step
    budget. That relation is exactly what should be written symbolically.
    """
    src = ("def test_it():\n"
           "    assert 0 < MAX_GATE_REFUSALS <= MAX_STEPS // 4\n")
    assert _offences(src, {"MAX_GATE_REFUSALS": 3, "MAX_STEPS": 24}) == []


def test_handing_the_threshold_to_the_code_under_test_is_not_an_offence():
    """Exemption 2, and it is also a real test in this suite.

    `test_reread_is_not_progress.py` passes `cap=MAX_OBSERVATION_CHARS` into
    the function it is testing. The function is then not reading the constant
    at all, so the test is in control of the number it asserts about.
    """
    src = ("def test_it():\n"
           "    out = restated('read_file', long, steps, cap=MAX_OBSERVATION_CHARS)\n"
           "    assert out == ''\n")
    assert _offences(src, {"MAX_OBSERVATION_CHARS": 6000}) == []


def test_the_digit_check_does_not_match_a_number_inside_another_number():
    """`3` must not be cleared by `13`, `0.3`, `x3` or `1,300`.

    A sloppy substring search here would make the whole rule vacuous: almost
    every file contains the digit 3 somewhere.
    """
    for near in ("13", "0.3", "x3", "1,300", "2026-09-03T3"):
        assert not _writes_the_number(f"a = {near}\n", 3), near
    assert _writes_the_number("a = 3\n", 3)
    assert _writes_the_number("cap is 28,600 live\n", 28600)
    assert _writes_the_number("n = 50_000\n", 50000)
