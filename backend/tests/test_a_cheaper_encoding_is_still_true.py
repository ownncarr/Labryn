"""A cheaper observation is worthless if it says something different.

`compact.encode` exists to cut tokens, and every test here is about the other
half: that the cut never changes what the observation MEANS. A format that
saves 70% and makes one table row ambiguous has not saved anything -- it has
moved the cost from the bill to the answer, which is the trade this codebase
exists to refuse.

THE DANGEROUS CASE IS SPECIFIC. The table form is `a,b,c` per row and a list
cell is `x|y|z`, so a value that CONTAINS a comma or a pipe could make a reader
count the wrong number of fields. Every such case is tested for the property
that actually matters -- a reader splitting the row gets back the field count it
was promised -- rather than for a particular spelling of the escape.
"""
import json

import pytest

from app.engines.compact import encode, encode_if_smaller


def _rows(block: str) -> tuple[list[str], list[str]]:
    """(header fields, data lines) from a one-table encoding."""
    lines = [l for l in block.splitlines() if l.strip()]
    head = next(l for l in lines if "{" in l and l.rstrip().endswith(":"))
    fields = head[head.index("{") + 1:head.rindex("}")].split(",")
    body = [l.strip() for l in lines[lines.index(head) + 1:]]
    return fields, body


def _split(line: str) -> list[str]:
    """Split one row the way a reader would: commas, honouring quotes."""
    out, cur, quoted, i = [], "", False, 0
    while i < len(line):
        c = line[i]
        if c == '"':
            quoted = not quoted
            cur += c
        elif c == "," and not quoted:
            out.append(cur)
            cur = ""
        else:
            cur += c
        i += 1
    out.append(cur)
    return out


# ---------------------------------------------------------------- the saving
def test_a_uniform_table_beats_json_by_a_lot():
    data = {"result": [{"country": c, "n": i} for i, c in enumerate("ABCDEFGH")]}
    packed, raw = encode(data), json.dumps(data, indent=2)
    assert len(packed) < len(raw) / 2, (
        f"the whole point is the saving; got {len(packed)} vs {len(raw)}")


def test_the_keys_appear_once_not_once_per_row():
    data = {"rows": [{"alpha": 1, "beta": 2} for _ in range(20)]}
    assert encode(data).count("alpha") == 1


# ------------------------------------------------------- the row stays a row
def test_a_value_containing_a_comma_does_not_add_a_field():
    """The failure this format could most easily cause, and must not."""
    data = {"rows": [{"name": "Smith, John", "n": 1}, {"name": "Ada", "n": 2}]}
    fields, body = _rows(encode(data))
    assert len(fields) == 2
    for line in body:
        assert len(_split(line)) == 2, f"row {line!r} parses as {len(_split(line))} fields"


def test_a_list_cell_containing_a_comma_does_not_add_a_field():
    data = {"rows": [{"c": "x", "vals": ["a,b", "c"]}, {"c": "y", "vals": ["d"]}]}
    fields, body = _rows(encode(data))
    assert len(fields) == 2
    for line in body:
        assert len(_split(line)) == 2


def test_a_list_element_containing_the_cell_separator_abandons_the_table():
    """A `|` inside an element cannot be quoted away.

    Quoting fixes a COMMA, because the quote marks tell a reader where the cell
    ends. It fixes nothing for the pipe: a reader who splits `"a|b"` on the pipe
    still gets two values where there is one, quoted or not. So the only correct
    move is to stop using the tabular form for that list -- which costs tokens
    and is never wrong.
    """
    data = {"rows": [{"c": "x", "vals": ["a|b"]}, {"c": "y", "vals": ["d"]}]}
    out = encode(data)
    assert "{c,vals}" not in out, (
        "the row was tabularised anyway, so a pipe that separates and a pipe "
        f"that is content are now indistinguishable:\n{out}")
    # The DATA is still all there; only the layout gave way.
    assert "a|b" in out and "d" in out and "x" in out and "y" in out


def test_the_pipe_escape_hatch_is_not_over_eager():
    """NON-VACUITY for the test above.

    If `_is_cell` rejected every list, the assertion above would pass while the
    format quietly lost its biggest saving. A pipe-free list must still
    tabularise.
    """
    data = {"rows": [{"c": "x", "vals": ["a", "b"]}, {"c": "y", "vals": ["d"]}]}
    assert "{c,vals}" in encode(data)


def test_a_newline_in_a_value_does_not_become_a_new_row():
    data = {"rows": [{"t": "line one\nline two", "n": 1}, {"t": "flat", "n": 2}]}
    _, body = _rows(encode(data))
    assert len(body) == 2, f"two rows became {len(body)}"


# -------------------------------------------------------- nothing is dropped
@pytest.mark.parametrize("value", [0, 0.0, False, "", None, [], {}])
def test_falsy_values_survive(value):
    """`0` and `""` are measurements. A format that drops them for being empty
    turns a counted zero into an absent field, which is a different claim."""
    out = encode({"k": value})
    assert out.strip(), "the whole encoding vanished"
    assert out.startswith("k")


def test_every_row_of_a_long_table_is_present():
    data = {"rows": [{"i": i, "v": i * 2} for i in range(200)]}
    _, body = _rows(encode(data))
    assert len(body) == 200


@pytest.mark.parametrize("value", [
    0.120132,
    0.4336978848872935,   # a real pearson_r; the 6-dp rounding cut 10 digits
    1e-12,
    123456789.123456789,
    -0.000001234567,
])
def test_floats_are_never_rounded(value):
    """Rounding is a token saving that changes the number.

    The first version of this encoder emitted `repr(round(v, 6))`, and every
    test here passed because they all used values with six decimals or fewer.
    A real correlation coefficient went to the model as `0.433698` instead of
    `0.4336978848872935` -- and the evidence gate, which matches a quoted
    figure against the measurement behind it, could no longer see they were
    the same number.

    `repr` emits the shortest string that round-trips exactly, so nothing is
    paid for this.
    """
    out = encode({"x": value})
    assert float(out.split(":", 1)[1].strip()) == value, (
        f"{out!r} does not read back as {value!r}"
    )


def test_a_float_that_is_whole_loses_only_the_trailing_zero():
    assert encode({"n": 23040.0}).strip() == "n: 23040"


# ------------------------------------------------------------- the fallbacks
def test_ragged_rows_are_not_forced_into_a_table():
    """Different keys per row would need a ragged header. It must not pretend."""
    data = {"rows": [{"a": 1, "b": 2}, {"a": 3, "c": 4}]}
    out = encode(data)
    assert "{a,b}" not in out and "{a,c}" not in out


def test_a_dict_inside_a_row_is_not_flattened_into_a_cell():
    data = {"rows": [{"a": 1, "sub": {"x": 1}}, {"a": 2, "sub": {"x": 2}}]}
    out = encode(data)
    assert "{a,sub}" not in out, "a nested dict was put in a cell with no nesting syntax"


def test_encode_if_smaller_never_returns_the_bigger_one():
    for obj in [{"a": 1}, {"rows": [{"a": 1, "b": 2}] * 9}, {"x": {"y": {"z": 1}}}, [1, 2, 3]]:
        raw = json.dumps(obj, indent=2, default=str)
        assert len(encode_if_smaller(obj, json_text=raw)) <= len(raw)


def test_an_unencodable_object_falls_back_rather_than_raising():
    class Odd:
        def __repr__(self):
            return "<odd>"

    out = encode({"k": Odd()})
    assert isinstance(out, str) and out


# ------------------------------------------------- NON-VACUITY for the above
def test_the_reader_used_by_these_tests_can_actually_be_fooled():
    """If `_split` ignored quoting it would pass every test above by accident.

    This asserts the check has teeth: a naive comma split on a quoted value
    DOES produce the wrong field count, which is the thing the encoder is being
    credited with preventing.
    """
    line = '"Smith, John",1'
    assert len(line.split(",")) == 3, "the naive split is supposed to be wrong here"
    assert len(_split(line)) == 2, "the quote-aware split is what the tests rely on"
