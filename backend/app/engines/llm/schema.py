"""Schema compilation, deterministic JSON repair, and local validation.

THE PORTABILITY RULE: the provider guarantees SHAPE, we guarantee VALUES.

Providers disagree about which JSON Schema keywords they accept, and the
disagreement is not symmetric:
  - Anthropic rejects minimum/maximum/multipleOf, minLength/maxLength, pattern,
    recursion, external $ref, additionalProperties other than false, non-scalar
    enums; array minItems only 0 or 1.
  - OpenAI strict mode requires additionalProperties:false AND every property in
    `required` (optional is expressed as a nullable union), but does allow
    recursion via $ref:"#".

So `to_wire_schema()` emits the INTERSECTION (closed objects, all fields
required, optional-as-nullable, no numeric/string/array constraints, no
recursion, scalar enums) and returns the list of keywords it stripped.
`validate()` then enforces the FULL original schema locally. One source of
truth, two representations. A stripped constraint that is not re-enforced
locally is a silently downgraded guarantee, which is why the strips are
returned rather than swallowed.

`default` is stripped and never re-applied: filling a missing required field
from a schema default manufactures a value the model never produced. That is
fabrication with extra steps.
"""
from __future__ import annotations

import json
import re
from typing import Any, Optional

# Keywords no portable profile may carry to the wire. Enforced locally instead.
UNSUPPORTED_KEYWORDS = frozenset({
    "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
    "minLength", "maxLength", "pattern", "format",
    "minItems", "maxItems", "uniqueItems",
    "minProperties", "maxProperties",
    "default", "examples", "$comment", "allOf", "oneOf", "not",
})


def _inline_refs(node: Any, defs: dict[str, Any], seen: tuple[str, ...] = ()) -> Any:
    """Inline $defs/$ref.

    Recursion is unsupported by Anthropic, so a cycle collapses to an
    unconstrained object rather than emitting a ref the provider will reject.
    """
    if isinstance(node, list):
        return [_inline_refs(x, defs, seen) for x in node]
    if not isinstance(node, dict):
        return node
    ref = node.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/$defs/"):
        name = ref.split("/")[-1]
        if name in seen:
            return {"type": "object", "additionalProperties": False, "properties": {}}
        target = defs.get(name)
        if target is None:
            return {"type": "object", "additionalProperties": False, "properties": {}}
        merged = _inline_refs(target, defs, seen + (name,))
        extra = {k: v for k, v in node.items() if k != "$ref"}
        if isinstance(merged, dict) and extra:
            merged = {**merged, **extra}
        return merged
    return {k: _inline_refs(v, defs, seen) for k, v in node.items()}


def to_wire_schema(
    schema: dict[str, Any], *, strict: bool = False,
) -> tuple[dict[str, Any], list[str]]:
    """Compile a JSON Schema to the cross-provider intersection profile.

    Returns (wire_schema, stripped) where `stripped` names every constraint the
    provider will not see and the local validator must therefore enforce.

    `strict` is OpenAI's structured-output mode: a CLOSED object with every key
    required, optionality expressed as a nullable union. It is off by default
    because it used to be on for everyone, and it is not free. Measured on the
    real provider with the real 44-property ACTION_SCHEMA:

        strict=True   44 keys returned, 2,547 output tokens, 12.5s
        strict=False   3 keys returned,     48 output tokens,  3.1s

    Same schema, same model, same prompt. Obliging a model to emit every key of
    a wide union means paying for 41 empty fields on every single call, and the
    cost lands in output tokens, which are the expensive ones. Turn it on where
    the provider demands it and nowhere else.
    """
    defs = schema.get("$defs") or schema.get("definitions") or {}
    resolved = _inline_refs(
        {k: v for k, v in schema.items() if k not in ("$defs", "definitions")}, defs
    )
    stripped: list[str] = []

    def walk(node: Any, path: str) -> Any:
        if isinstance(node, list):
            return [walk(x, path + "[]") for x in node]
        if not isinstance(node, dict):
            return node
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key in UNSUPPORTED_KEYWORDS:
                stripped.append((path + "." + key) if path else key)
                continue
            if key == "enum" and isinstance(value, list):
                # Non-scalar enum members are not portable.
                scalars = [v for v in value if isinstance(v, (str, int, float, bool)) or v is None]
                if len(scalars) != len(value):
                    stripped.append(path + ".enum(non-scalar members)")
                out[key] = scalars
                continue
            if key == "properties" and isinstance(value, dict):
                out[key] = {
                    k: walk(v, (path + "." + k) if path else k) for k, v in value.items()
                }
                continue
            out[key] = walk(value, path)

        if out.get("type") == "object" or "properties" in out:
            out.setdefault("type", "object")
            props = out.get("properties") or {}
            out["properties"] = props
            # OpenAI strict mode demands a CLOSED object with every key
            # required; optionality becomes a nullable union. That is one
            # provider's rule and it used to be applied to every provider's wire
            # schema, which is expensive in the one place cost is measured in
            # output tokens: obliged to emit all 44 ACTION_SCHEMA keys, the model
            # produced 2,547 output tokens where the same schema with `required`
            # left alone produced 48, and took 12.5s instead of 3.1s.
            #
            # So it is opt-in now. `strict` is a property of the STRATEGY that
            # needs it, not of JSON Schema.
            if strict:
                if out.get("additionalProperties") is not False:
                    if "additionalProperties" in out:
                        stripped.append(path + ".additionalProperties")
                    out["additionalProperties"] = False
            required = list(props.keys()) if strict else list(node.get("required") or [])
            if strict and props and set(node.get("required") or []) != set(required):
                stripped.append(
                    path + ".required(widened to all keys; optionality enforced locally)"
                )
            if props:
                out["required"] = required
            else:
                out.pop("required", None)
        return out

    wire = walk(resolved, "")
    return wire, stripped


# ---------------------------------------------------------------------------
# FREE-FORM MAPS. The one shape the closed-object profile cannot carry.
# ---------------------------------------------------------------------------
#
# THE DEFECT, measured on alpha 05B. `agg` was declared the honest way for a
# column -> function map:
#
#     "agg": {"type": "object", "description": "column -> function"}
#
# An object whose keys are DATA has no `properties`, and `to_wire_schema` gives
# every object a `properties` key -- so what reached the provider was
#
#     "agg": {"type": "object", "properties": {}}
#
# which does not mean "any object". It means "an object with no permitted
# fields", and a decoder honouring it emits `{}`. `_need` reads `{}` as absent
# and refuses the op. The model is then told it forgot an argument it did send,
# fixes nothing because nothing was broken on its side, and sends it again:
# 05B burned TWELVE consecutive `transform_data` steps this way, two of them
# announcing "with a correctly formatted agg dictionary". It could not win.
#
# The same shape is on `map` (astype/rename) and on `args`, and `args` is the
# tell: the comment above it in ACTION_SCHEMA records this exact bug being
# found and fixed once already, by DECLARING the key. Declaring it got the key
# through and left its contents being emptied one level down. This is that bug
# at the layer it actually lives on.
#
# So a free-form map travels as an ARRAY OF PAIRS, which the profile can
# express exactly, and is folded back to a dict on arrival.

#: The wire form of a column -> value map. `value` is a string because every
#: free-form map in this system maps a name to a name ("sum", "numeric",
#: "churned"); a map needing richer values wants a real schema, not this.
def mapping_schema(description: str) -> dict[str, Any]:
    return {
        "type": "array",
        "description": description + " Send one {column, value} entry per pair.",
        "items": {
            "type": "object",
            "properties": {
                "column": {"type": "string", "description": "the key."},
                "value": {"type": "string", "description": "what it maps to."},
            },
            "required": ["column", "value"],
        },
    }


def pairs_to_mapping(value: Any) -> Any:
    """Fold a [{column, value}, ...] list back into a dict. Idempotent.

    Anything that is not that shape is returned UNCHANGED -- a provider that
    can carry a real map still sends a dict, and this must not mangle it. The
    engines therefore accept both forms and neither has to know which provider
    answered.
    """
    if not isinstance(value, list) or not value:
        return value
    out: dict[str, Any] = {}
    for item in value:
        if not isinstance(item, dict):
            return value
        keys = set(item)
        if not ({"column", "value"} <= keys) or not (keys <= {"column", "value"}):
            return value
        column = item["column"]
        if not isinstance(column, str):
            return value
        out[column] = item["value"]
    return out


# ---------------------------------------------------------------------------
# Deterministic repair: free, no tokens, fixes most tier-3/4 failures.
# Always tried BEFORE spending a billed re-ask.
# ---------------------------------------------------------------------------
_FENCE = re.compile(r"[`]{3}(?:json|JSON)?\s*(.*?)[`]{3}", re.DOTALL)
_TRAILING_COMMA = re.compile(r",\s*([}\]])")


def _balanced_span(text: str, open_ch: str, close_ch: str) -> Optional[str]:
    start = text.find(open_ch)
    if start < 0:
        return None
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return None


def extract_json(text: str) -> Optional[Any]:
    """Tolerant extraction. Returns None rather than a guess when nothing parses."""
    if not text:
        return None
    candidates: list[str] = []
    fenced = _FENCE.search(text)
    if fenced:
        candidates.append(fenced.group(1))
    candidates.append(text)

    for candidate in candidates:
        candidate = candidate.strip()
        for blob in (
            candidate,
            _balanced_span(candidate, "{", "}"),
            _balanced_span(candidate, "[", "]"),
        ):
            if not blob:
                continue
            for attempt in (blob, _TRAILING_COMMA.sub(r"\1", blob)):
                try:
                    return json.loads(attempt)
                except (json.JSONDecodeError, ValueError):
                    continue
    return None


def unwrap_single_key(data: Any, schema: dict[str, Any]) -> Any:
    """Unwrap {"result": {...}} when the schema does not declare that key."""
    if not isinstance(data, dict) or len(data) != 1:
        return data
    key, inner = next(iter(data.items()))
    props = (schema or {}).get("properties") or {}
    if key not in props and isinstance(inner, (dict, list)):
        return inner
    return data


# ---------------------------------------------------------------------------
# Local validation against the FULL schema (including the stripped keywords).
# Minimal on purpose: it must cover exactly what to_wire_schema() removes.
# ---------------------------------------------------------------------------
_TYPES: dict[str, Any] = {
    "object": dict, "array": list, "string": str, "boolean": bool,
    "number": (int, float), "integer": int, "null": type(None),
}


def _py_types(names: list[str]) -> tuple:
    out: list[Any] = []
    for name in names:
        entry = _TYPES.get(name)
        if entry is None:
            continue
        if isinstance(entry, tuple):
            out.extend(entry)
        else:
            out.append(entry)
    return tuple(out)


def validate(data: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    """Return a list of human-readable violations. Empty list == valid."""
    errors: list[str] = []
    if not isinstance(schema, dict):
        return errors
    defs = schema.get("$defs") or schema.get("definitions") or {}
    if defs:
        schema = _inline_refs(
            {k: v for k, v in schema.items() if k not in ("$defs", "definitions")}, defs
        )

    # A UNION IS A CONSTRAINT, and this validator did not know the word.
    #
    # `agent_loop.compressed_action_schema` returns `{"anyOf": [...]}` -- one
    # branch per reachable tool, each pinning `tool` to a single enum value and
    # declaring exactly that tool's required arguments. That discriminated union
    # is the measured fix recorded in `REQUIRED_ARGS`: a flat bag of optional
    # properties got the needed argument 0 times in 3, the union got it 3 in 3.
    #
    # IT WAS NEVER ENFORCED HERE. A top-level `{"anyOf": [...]}` carries no
    # `type`, no `properties` and no `required`, so every check below skipped it
    # and `validate` returned [] for ANY input. `{"tool": "reproduce"}` -- a
    # tool in none of the branches, with no arguments at all -- was valid.
    #
    # MEASURED, BLADE `reading` on gpt-oss-20b, runs 3-9. The model emitted
    # `{"tool": "reproduce"}`, `{"tool": "edit_file", "url": ""}` and
    # `{"tool": "list_files", "value_key": ""}`; all passed, all were
    # dispatched, all failed on a missing argument, and each cost a step. And
    # because `_with_repair_turn` fires only when `errors` is non-empty, the
    # model was never once asked to correct itself.
    #
    # WHICH BRANCH'S ERRORS TO REPORT is the whole usefulness of this. For a
    # union discriminated on `tool`, a branch whose discriminator MATCHED is
    # talking about the call the model actually made -- "missing required
    # property 'path'" -- while every other branch only says the tool name is
    # wrong. So a matched branch wins; if none matched, the fewest errors win,
    # and that message names the tools that do exist.
    for key in ("anyOf", "oneOf"):
        branches = [b for b in (schema.get(key) or []) if isinstance(b, dict)]
        if not branches:
            continue
        per = [validate(data, branch, path) for branch in branches]
        if any(not found for found in per):
            continue                                   # one branch accepted it
        discriminated = [found for found in per
                         if not any(": value " in e and e.endswith("]") and ".tool:" in e
                                    for e in found)]
        errors.extend(min(discriminated or per, key=len))

    for branch in (schema.get("allOf") or []):
        if isinstance(branch, dict):
            errors.extend(validate(data, branch, path))

    types = schema.get("type")
    if types is not None:
        allowed = types if isinstance(types, list) else [types]
        py_types = _py_types(allowed)
        if py_types:
            # bool is a subclass of int, so a bool must not satisfy number/integer.
            ok = isinstance(data, py_types) and not (
                isinstance(data, bool) and "boolean" not in allowed
            )
            if not ok:
                errors.append(
                    path + ": expected type " + str(allowed) + ", got " + type(data).__name__
                )
                return errors

    if "enum" in schema and data not in schema["enum"]:
        errors.append(path + ": value " + repr(data) + " not in enum " + str(schema["enum"]))

    if isinstance(data, str):
        if "minLength" in schema and len(data) < schema["minLength"]:
            errors.append(path + ": shorter than minLength " + str(schema["minLength"]))
        if "maxLength" in schema and len(data) > schema["maxLength"]:
            errors.append(path + ": longer than maxLength " + str(schema["maxLength"]))
        pattern = schema.get("pattern")
        if pattern and not re.search(pattern, data):
            errors.append(path + ": does not match pattern " + str(pattern))

    if isinstance(data, (int, float)) and not isinstance(data, bool):
        if "minimum" in schema and data < schema["minimum"]:
            errors.append(path + ": " + str(data) + " < minimum " + str(schema["minimum"]))
        if "maximum" in schema and data > schema["maximum"]:
            errors.append(path + ": " + str(data) + " > maximum " + str(schema["maximum"]))

    if isinstance(data, list):
        if "minItems" in schema and len(data) < schema["minItems"]:
            errors.append(path + ": fewer than minItems " + str(schema["minItems"]))
        if "maxItems" in schema and len(data) > schema["maxItems"]:
            errors.append(path + ": more than maxItems " + str(schema["maxItems"]))
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for i, item in enumerate(data):
                errors.extend(validate(item, item_schema, path + "[" + str(i) + "]"))

    if isinstance(data, dict):
        props = schema.get("properties") or {}
        for key in schema.get("required") or []:
            if key not in data:
                errors.append(path + ": missing required property '" + str(key) + "'")
        for key, value in data.items():
            if key in props:
                errors.extend(validate(value, props[key], path + "." + str(key)))
            elif schema.get("additionalProperties") is False and props:
                errors.append(path + ": unexpected property '" + str(key) + "'")
    return errors


def null_stripped(data: Any) -> Any:
    """Drop keys whose value is null.

    The wire profile makes every field required and expresses optionality as a
    nullable union, so an absent answer arrives as null. Passing that through as
    a real value would be the same lie as a default: the key is removed and the
    caller sees an absence.
    """
    if isinstance(data, dict):
        return {k: null_stripped(v) for k, v in data.items() if v is not None}
    if isinstance(data, list):
        return [null_stripped(x) for x in data]
    return data
