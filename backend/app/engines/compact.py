"""TOON: tool observations encoded for a token budget instead of a parser.

WHY NOT JSON. A tool observation is read once, by a model, and thrown away. It
is never parsed back by this codebase. So every byte JSON spends on machine
round-tripping -- repeated keys, braces, quotes around strings that contain
nothing needing escape -- is paid on every remaining turn of the run, because
the observation stays in HISTORY.

MEASURED, on this harness's own output:

    profile_dataset    JSON indent=2  3,694 tok  (14,777 chars)
                       JSON compact   2,420 tok
                       TOON           1,105 tok  ( 4,420 chars)   -70%
    aggregate, 8 rows  JSON indent=2    130 tok
                       TOON              28 tok                   -78%

The saving is not cleverness, it is arithmetic: an array of N uniform objects
repeats its keys N times in JSON and once in TOON. `profile_dataset` returns 21
column objects of 9 fields each -- 189 key repetitions that carry no
information after the first row.

IT IS ALSO A CORRECTNESS FIX, WHICH IS THE BIGGER HALF. Observations are capped
at `MAX_OBSERVATION_CHARS` = 6,000, and that 14,777-character profile was
reaching the model as its first 6,000 characters -- 13 of 21 columns, with the
rest cut. The same profile encodes to 4,420 characters and arrives WHOLE. A
format that fits is worth more than a format that is cheap.

WHAT THIS IS NOT. It is not a serialisation format: nothing reads it back, and
`decode` does not exist on purpose. Anything this cannot render unambiguously
falls back to JSON rather than emitting something a reader could misread --
being cheap is never worth being wrong, and a table whose delimiters are also
in its data is worse than the JSON it replaced.
"""
from __future__ import annotations

import json
from typing import Any

#: EVERY `json.dumps` here passes `ensure_ascii=False`. These strings are a
#: DISPLAY path to the model and nothing re-parses them, so the default
#: escaping buys nothing and costs six characters for every em dash, arrow or
#: accented name -- paid again on every turn the observation stays in HISTORY.
#:
#: Table cells are comma-separated, so a value containing one of these has to be
#: quoted or the row becomes ambiguous about how many fields it has.
_NEEDS_QUOTING = (",", "\n", '"', ":")

#: Separator INSIDE one table cell that holds a list.
#:
#: `profile_dataset` is the reason this exists. Its 21 column objects each carry
#: `sampleValues` and `levels` -- lists -- and a table that refused any
#: non-scalar cell rejected the single most expensive observation the harness
#: produces, falling back to one indented object per column and repeating all
#: nine keys 21 times. Admitting list cells took that observation from 53% saved
#: to 80%.
#:
#: The pipe is safe because the cell is quoted whenever its content contains
#: either delimiter: a bare cell provably holds neither, so splitting it on the
#: pipe cannot be wrong. That is the same guarantee the comma has at row level,
#: applied one layer down.
_CELL_LIST_SEP = "|"

#: Below this, a table's header line costs more than the keys it saves. Two rows
#: of three fields is 1 header + 2 rows against 2 brace-pairs -- a wash, and the
#: JSON is more familiar to a model. The saving only compounds with row count.
_MIN_TABLE_ROWS = 2

#: A list of scalars renders inline up to this length, then one per line. Purely
#: legibility: a 400-element inline list is a wall no reader can scan.
_MAX_INLINE_ITEMS = 12

#: How deep to go before giving up and emitting JSON. Depth is where an indented
#: format stops being readable, and a deeply nested observation is rare enough
#: that the fallback costs nothing in practice.
_MAX_DEPTH = 6


def _scalar(v: Any) -> str:
    """One value, as short as it can be without becoming ambiguous."""
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, float):
        # Trailing zeros are tokens. `23040.0` and `23040` are the same number
        # to a reader, and the shorter one is also the one a person would write.
        if v == int(v) and abs(v) < 1e15:
            return str(int(v))
        # NEVER ROUNDED. This was `repr(round(v, 6))`, which is a saving of a
        # few characters paid for in precision the harness does not own:
        # `pearson_r = 0.4336978848872935` reached the model as `0.433698`, and
        # the evidence gate then could not match the figure an answer quoted
        # against the measurement that produced it. An observation is the record
        # of what was MEASURED; shortening a measurement is changing it.
        #
        # `repr` already emits the shortest string that round-trips exactly, so
        # the compact spelling and the exact one are the same thing here.
        return repr(v)
    if isinstance(v, int):
        return str(v)
    s = str(v)
    if s == "":
        return '""'
    if any(c in s for c in _NEEDS_QUOTING):
        return json.dumps(s, ensure_ascii=False)
    return s


def _is_scalar(v: Any) -> bool:
    return v is None or isinstance(v, (str, int, float, bool))


def _bare(v: Any) -> str:
    """A scalar with NO quoting of its own.

    Quoting happens exactly once, at the cell. An earlier version quoted each
    element AND the cell around them, and the escaped quotes inside made a
    two-field row parse as three -- the precise corruption this format promises
    not to cause, produced by the escaping meant to prevent it. Numbers still
    route through `_scalar` for their shortening; only the quoting is skipped.
    """
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return _scalar(v)
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    return str(v)


def _is_cell(v: Any) -> bool:
    """Can `v` live in one table cell, unambiguously?

    A scalar always can -- quoting settles any delimiter it contains. A list
    can only when no element contains the CELL separator: quoting the joined
    string would hide that ambiguity rather than remove it, because a reader
    still could not tell which pipe separates and which is content. Such a row
    makes the WHOLE list non-tabular and it falls back to the object form,
    which costs tokens and is never wrong.
    """
    if _is_scalar(v):
        return True
    if not isinstance(v, (list, tuple)):
        return False
    return all(_is_scalar(i) and _CELL_LIST_SEP not in _bare(i) for i in v)


def _cell(v: Any) -> str:
    """One table cell. Quoted once, at this level, or not at all."""
    if _is_scalar(v):
        return _scalar(v)
    items = list(v)
    if not items:
        return "[]"
    joined = _CELL_LIST_SEP.join(_bare(i) for i in items)
    return json.dumps(joined, ensure_ascii=False) if any(c in joined for c in _NEEDS_QUOTING) else joined


def _tabular(rows: list[Any]) -> list[str] | None:
    """The shared field order, if these rows ARE a table. None if they are not.

    A table requires every row to be a dict with the SAME keys and values that
    fit in a cell -- a scalar, or a flat list of them (see `_cell`). Differing
    keys would need a ragged header; a DICT inside a cell would need a nesting
    syntax this format does not have. Rather than invent one, such a list
    renders as a list of objects -- still cheaper than JSON, just not as cheap.
    """
    if len(rows) < _MIN_TABLE_ROWS or not all(isinstance(r, dict) for r in rows):
        return None
    keys = list(rows[0].keys())
    if not keys:
        return None
    key_set = set(keys)
    for r in rows:
        if set(r.keys()) != key_set:
            return None
        if not all(_is_cell(v) for v in r.values()):
            return None
    return keys


def _lines(value: Any, name: str, indent: int, depth: int) -> list[str]:
    pad = "  " * indent
    if depth > _MAX_DEPTH:
        return [f"{pad}{name}: {json.dumps(value, default=str, ensure_ascii=False)}"]

    if _is_scalar(value):
        return [f"{pad}{name}: {_scalar(value)}"]

    if isinstance(value, dict):
        if not value:
            return [f"{pad}{name}: {{}}"]
        out = [f"{pad}{name}:"]
        for k, v in value.items():
            out.extend(_lines(v, str(k), indent + 1, depth + 1))
        return out

    if isinstance(value, (list, tuple)):
        items = list(value)
        if not items:
            return [f"{pad}{name}: []"]

        # THE WHOLE POINT: N objects, one header, N rows of values.
        keys = _tabular(items)
        if keys:
            out = [f"{pad}{name}[{len(items)}]{{{','.join(keys)}}}:"]
            cell_pad = "  " * (indent + 1)
            for r in items:
                out.append(cell_pad + ",".join(_cell(r[k]) for k in keys))
            return out

        if all(_is_scalar(i) for i in items):
            if len(items) <= _MAX_INLINE_ITEMS:
                return [f"{pad}{name}[{len(items)}]: " + ",".join(_scalar(i) for i in items)]
            out = [f"{pad}{name}[{len(items)}]:"]
            cell_pad = "  " * (indent + 1)
            out.extend(cell_pad + _scalar(i) for i in items)
            return out

        # Mixed or nested: index each element so a reader can refer to one.
        out = [f"{pad}{name}[{len(items)}]:"]
        for i, item in enumerate(items):
            out.extend(_lines(item, f"[{i}]", indent + 1, depth + 1))
        return out

    return [f"{pad}{name}: {_scalar(str(value))}"]


def encode(obj: Any) -> str:
    """`obj` as TOON. Falls back to JSON for anything it cannot render cleanly.

    The fallback is not a failure path to be minimised -- it is the guarantee
    that makes the format safe to put in front of a model. Encoding must never
    be the reason an observation is wrong.
    """
    try:
        if _is_scalar(obj):
            return _scalar(obj)
        if isinstance(obj, dict):
            out: list[str] = []
            for k, v in obj.items():
                out.extend(_lines(v, str(k), 0, 0))
            return "\n".join(out)
        if isinstance(obj, (list, tuple)):
            return "\n".join(_lines(list(obj), "items", 0, 0))
    except Exception:
        pass
    return json.dumps(obj, indent=2, default=str, ensure_ascii=False)


def encode_if_smaller(obj: Any, *, json_text: str | None = None) -> str:
    """TOON, but only when it actually wins. Otherwise the JSON, unchanged.

    MEASURED PER OBSERVATION, not assumed once and applied everywhere. TOON
    beats JSON on tables by a mile and can LOSE on a small scalar-only object,
    where its key-per-line costs more than the braces it removes. Deciding by
    comparison means the harness cannot be made worse by a shape nobody
    anticipated -- which is the same reason `encode` keeps its JSON fallback.
    """
    fallback = json_text if json_text is not None else json.dumps(obj, indent=2, default=str, ensure_ascii=False)
    try:
        packed = encode(obj)
    except Exception:
        return fallback
    return packed if len(packed) < len(fallback) else fallback
