"""Mutation-test the rewritten test_modes guard.

The coordinator mutation-tested `test_welcome_layout_tracks` (six mutations) and
did NOT claim any for `test_modes`. A guard rewritten so it goes green is the
one thing this repo punishes hardest, so: does the new guard still REFUSE?

Driven at the HTML level rather than by editing TopBar.tsx -- the guard's whole
discriminating power is `_modes()` plus the two assertions, and a fabricated
render exercises them without touching another agent's product file.
"""
import sys

sys.path.insert(0, "backend")
sys.path.insert(0, "backend/tests")

from tests.test_modes import _modes  # noqa: E402


def render(options, label='aria-label="Workspace mode"'):
    """A header containing one <select>.

    An option is `(value, selected)` or `(value, selected, disabled)`.

    THE THIRD ELEMENT WAS ADDED AFTER THIS PROBE GOT ITS OWN MEDICINE. It
    emitted only `selected`, so the case named "a disabled prompt row" rendered
    `<option value="placeholder">` -- a plain bare value with no `disabled`
    attribute anywhere in it. The guard refused it, correctly, and this probe
    reported that refusal under a name describing a render it had never built.
    That is the defect this whole exchange was about -- a claim slightly larger
    than what was checked -- committed by the probe that was hunting it.
    """
    body = "".join(
        f'<option value="{v}"{" disabled" if (len(o) > 2 and o[2]) else ""}'
        f'{" selected" if s else ""}>{v}</option>'
        for o in options
        for v, s in [(o[0], o[1])]
    )
    return (
        '<header><div class="pane-header">'
        f"<select {label} class=\"t-mono\">{body}</select>"
        "</div></header>"
    )


HEALTHY = [("mode:build", True), ("mode:execute", False),
           ("route:/bench", False), ("route:/design", False)]


def guard(html, workspace_mode):
    """The two assertions the rewritten tests make, as one callable."""
    modes = _modes(html)
    assert set(modes) == {"build", "execute"}, f"options are {sorted(modes)}"
    chosen = [m for m, sel in modes.items() if sel]
    assert chosen == [workspace_mode], f"box shows {chosen}, server says {workspace_mode}"


def check(name, html, workspace_mode, must_fail):
    try:
        guard(html, workspace_mode)
        caught = False
        why = ""
    except AssertionError as e:
        caught, why = True, str(e)[:90]
    verdict = "CAUGHT" if caught else "MISSED"
    ok = caught == must_fail
    print(f"  {'ok ' if ok else 'BAD'} {name:<52s} {verdict:<7s} {why}")
    return ok


print("CONTROL — the healthy render must PASS")
allok = check("healthy render, workspace in build", render(HEALTHY), "build", must_fail=False)

print()
print("MUTATIONS — each must be CAUGHT")
m = [
    # 1. the defect the docstring is about: the box shows a mode the server is not in
    ("wrong mode selected (server build, box execute)",
     render([("mode:build", False), ("mode:execute", True), ("route:/bench", False)]), "build"),
    # 2. what `"selected" in html` could never see: a ROUTE is selected, no mode is
    ("a route is selected and no mode is",
     render([("mode:build", False), ("mode:execute", False), ("route:/bench", True)]), "build"),
    # 3. a mode the reader cannot choose is a state they cannot leave
    ("the execute option is gone",
     render([("mode:build", True), ("route:/bench", False)]), "build"),
    # 4. nothing is selected at all -- the empty box the unset test exists for
    ("no option is selected",
     render([("mode:build", False), ("mode:execute", False)]), "build"),
    # 5. both modes selected -- a render that cannot be read
    ("both modes selected at once",
     render([("mode:build", True), ("mode:execute", True)]), "build"),
    # 6. the namespace is dropped, so a route becomes indistinguishable from a mode
    ("namespace dropped: values are bare again",
     render([("build", True), ("execute", False), ("/bench", False)]), "build"),
]
for name, html, mode in m:
    allok &= check(name, html, mode, must_fail=True)

print()
print("PARTIAL NAMESPACE LOSS — added after `01a06cf` closed the ALL-dropped case")
print("  (the guard's comment says the namespace is what keeps a mode and a route")
print("   apart; these ask whether it still proves that when only SOME values lose it)")
for name, opts, expect in [
    ("one MODE loses its prefix",
     [("mode:build", True), ("execute", False), ("route:/bench", False)], "red, wrong sentence"),
    ("the ROUTES lose theirs, the modes keep",
     [("mode:build", True), ("mode:execute", False), ("/bench", False)], "SILENT"),
]:
    try:
        guard(render(opts), "build")
        print(f"  MISSED  {name:<38s} -> nothing said ({expect})")
    except AssertionError as e:
        print(f"  red     {name:<38s} -> {str(e)[:62]}")

print()
print("OVER-FIRING — the direction the first four rounds never tested.")
print("  `c8ca616` widened the rule to \"every option is namespaced\"; widening is")
print("  what makes a guard refuse a CORRECT control (LOOP.md Gate 1). Every case")
print("  below is re-rendered through the fixed helper, so a case that says")
print("  `disabled` now actually carries the attribute.")
for name, opts, should_pass in [
    ("disabled prompt row, NON-empty value", [("placeholder", False, True), ("mode:build", True), ("mode:execute", False)], True),
    ("the SAME row without `disabled`", [("placeholder", False, False), ("mode:build", True), ("mode:execute", False)], False),
    ("empty placeholder value=\"\"", [("", False, False), ("mode:build", True), ("mode:execute", False)], True),
    ("a third namespace, a future surface kind", [("mode:build", True), ("mode:execute", False), ("panel:notes", False)], True),
    ("a route whose path contains a colon", [("mode:build", True), ("mode:execute", False), ("route:/b:c", False)], True),
]:
    try:
        got = _modes(render(opts))
        verdict, why = "passes", str(got)
    except AssertionError as e:
        verdict, why = "REFUSES", str(e)[:52]
    mark = "ok " if (verdict == "passes") == should_pass else "BAD"
    print(f"  {mark} {name:<42s} {verdict:<8s} {why[:56]}")

print()
print("MUTATION — the selector itself is gone; the parser must REFUSE, not return {}")
try:
    _modes("<header>no select here at all</header>")
    print("  BAD  missing selector                                MISSED")
    allok = False
except AssertionError as e:
    print(f"  ok   missing selector                                CAUGHT {str(e)[:60]}")

print()
print("ALL MUTATIONS BEHAVED" if allok else "A MUTATION WAS MISSED")
sys.exit(0 if allok else 1)
