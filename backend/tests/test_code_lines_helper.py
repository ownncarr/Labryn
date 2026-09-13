"""`code_lines` must remove comments and NOTHING else.

Found the hard way: `COMMENT_STARTS` carried a bare `"*"` for the JSDoc
continuation marker, so every PYTHON line beginning with a star was deleted from
the stripped source — `**{...}` dict unpacking, a `*args` continuation, a
starred unpack in a call.

Two failure modes, and the second is the dangerous one:

  * `ast.parse` on the stripped source raised "closing parenthesis '}' does not
    match opening parenthesis '('" in a guard that had nothing to do with the
    change, which reads as a syntax error in the product;
  * a guard doing a plain substring scan saw source with a line MISSING, so a
    forbidden string on that line was invisible and the guard passed.

Every guard in this suite that scans a file is built on this helper, so a bug
here weakens all of them at once.
"""
import ast

from tests.conftest import code_lines, code_text


# ----------------------------------------------------------------------
# What must SURVIVE
# ----------------------------------------------------------------------
def test_python_dict_unpacking_is_not_a_comment():
    src = 'd = {\n    "a": 1,\n    **{k: v for k, v in pairs},\n}\n'
    assert "**{k: v for k, v in pairs}," in code_text(src)


def test_a_starred_argument_is_not_a_comment():
    src = "call(\n    first,\n    *rest,\n    **options,\n)\n"
    out = code_text(src)
    assert "*rest," in out and "**options," in out


def test_stripped_python_still_parses():
    """The end-to-end property. If a real line is removed, this raises."""
    src = (
        "def f(props, rest):\n"
        "    return {\n"
        '        "tool": {**props["tool"], "enum": rest},\n'
        "        **{n: props[n] for n in sorted(rest)\n"
        '           if n in props},\n'
        "    }\n"
    )
    ast.parse(code_text(src))


def test_a_multiplication_continuation_survives():
    src = "total = (\n    base\n    *factor\n)\n"
    assert "*factor" in code_text(src)


# ----------------------------------------------------------------------
# What must STILL be removed
# ----------------------------------------------------------------------
def test_a_jsdoc_continuation_is_still_a_comment():
    src = "/**\n * Does a thing.\n * @param x the thing\n */\nconst y = 1;\n"
    out = code_text(src)
    assert "Does a thing" not in out
    assert "@param" not in out
    assert "const y = 1;" in out


def test_a_lone_star_line_is_still_a_comment():
    assert code_lines("/*\n*\n*/\nreal = 1\n") == ["real = 1"]


def test_python_and_js_line_comments_are_still_removed():
    src = "# a python comment\nreal_py = 1\n// a js comment\nconst realJs = 1;\n"
    out = code_text(src)
    assert "a python comment" not in out and "a js comment" not in out
    assert "real_py = 1" in out and "const realJs = 1;" in out


def test_a_block_comment_does_not_leak_its_body():
    """The property the block-state machine exists for, kept alive."""
    src = "/* opener\nstill inside\n*/ tail = 1\nafter = 2\n"
    out = code_text(src)
    assert "still inside" not in out
    assert "tail = 1" in out and "after = 2" in out


def test_the_helper_is_not_vacuous():
    """NON-VACUITY. If `_is_comment` returned False for everything, every
    survival test above would pass against a helper that strips nothing."""
    assert code_text("# gone\nkept = 1\n") == "kept = 1"
