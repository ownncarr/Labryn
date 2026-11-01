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
            # NO INNER DESCRIPTIONS. `description` above already names the shape
            # AND gives a worked example ("column 'cases' value 'sum'"), so "the
            # key." and "what it maps to." restated it -- and this generator is
            # called once per transform op, so the pair rode SIX TIMES in the
            # wire schema of every call. `is_mapping_schema` recognises the form
            # by these property NAMES, so nothing downstream reads the prose.
            "properties": {
                "column": {"type": "string"},
                "value": {"type": "string"},
            },
            "required": ["column", "value"],
        },
    }


#: The keys a wire-form pair carries, read off `mapping_schema` rather than
#: retyped, so the recogniser below cannot drift from the emitter above it.
_MAPPING_KEYS = frozenset(mapping_schema("")["items"]["properties"])


def is_mapping_schema(schema: dict[str, Any]) -> bool:
    """Is this the wire form of a free-form map (see `mapping_schema`)?

    Structural, not a flag: any array whose items are exactly {column, value}
    IS that encoding, whoever built it.
    """
    items = schema.get("items")
    return (
        schema.get("type") == "array"
        and isinstance(items, dict)
        and set(items.get("properties") or {}) == _MAPPING_KEYS
    )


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
    schema = schema or {}
    props = schema.get("properties") or {}
    if not props:
        # A UNION HAS NO TOP-LEVEL `properties`, and reading the empty map as
        # "declares nothing" unwrapped real answers. `compressed_action_schema`
        # returns `{"anyOf": [...]}`, so `{"ops": [...]}` -- a declared key on
        # every `transform_data` branch -- was unwrapped to a bare list and then
        # failed validation as the wrong type. Key PRESENCE is all this needs,
        # so the branches are merged shallowly here rather than via
        # `agent_loop.schema_properties` (that lives on the other side of this
        # module's import edge, and needs a merged `tool` enum this does not).
        for branch in (schema.get("anyOf") or []) + (schema.get("oneOf") or []):
            if isinstance(branch, dict):
                props = {**props, **(branch.get("properties") or {})}
    # DECLARED IS NOT ENOUGH; THE DECLARED TYPE HAS TO FIT. Merging the branches
    # above fixed `{"ops": [...]}` and broke the case this function exists for:
    # the union's catch-all branch declares ~33 properties, so `action`, `args`,
    # `query`, `results` and `claims` are all "declared" now, and the classic
    # envelope `{"action": {"tool": "read_file", ...}}` -- unwrapped correctly
    # before the merge -- stayed wrapped and failed validation.
    #
    # `ops` is declared an ARRAY and arrives as a list, so it is the property.
    # `action` is declared a STRING and arrives as an object, so it is an
    # envelope whatever the name collision says. An undeclared key, or one whose
    # spec names no type, keeps the old answer.
    if isinstance(inner, (dict, list)) and not _admits(props.get(key), inner):
        return inner
    return data


def _admits(spec: Any, value: Any) -> bool:
    """Could `spec` hold `value`? An absent spec cannot; an untyped one can.

    Fails OPEN for an untyped declaration -- unwrapping a real property loses
    the payload, and leaving a wrapper on costs one repair turn.
    """
    if not isinstance(spec, dict):
        return False
    types = spec.get("type")
    if types is None:
        return True
    return isinstance(value, _py_types(types if isinstance(types, list) else [types]))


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


def _discriminators(branch: dict[str, Any]) -> dict[str, list]:
    """A branch's discriminator properties: REQUIRED, and constrained by enum.

    REQUIRED is what separates a discriminator from a value constraint. `tool`
    and `op` are required on every branch of their unions and pin one member
    each; `direction` and `comparator` are optional enums, which say what a
    value may BE, not which branch is being spoken. Treating those as
    discriminators would rule out the only branch that HAS a `direction` the
    moment the direction was the thing that was wrong.
    """
    props = branch.get("properties") or {}
    out: dict[str, list] = {}
    for name in branch.get("required") or []:
        spec = props.get(name)
        enum = spec.get("enum") if isinstance(spec, dict) else None
        if isinstance(enum, list):
            out[name] = enum
    return out


def restore_unique_discriminator(data: Any, schema: dict[str, Any]) -> Any:
    """Restore an omitted union selector only when one complete branch accepts it."""
    if not isinstance(data, dict):
        return data
    branches = schema.get("anyOf") or schema.get("oneOf") or []
    if not isinstance(branches, list):
        return data
    candidates: list[dict[str, Any]] = []
    for branch in branches:
        if not isinstance(branch, dict):
            continue
        selectors = _discriminators(branch)
        if len(selectors) != 1:
            continue
        name, values = next(iter(selectors.items()))
        if name in data:
            continue
        for value in values:
            candidate = {**data, name: value}
            if not validate(candidate, schema):
                candidates.append(candidate)
    return candidates[0] if len(candidates) == 1 else data


def _discriminated_out(data: Any, branch: dict[str, Any]) -> bool:
    """Did this branch's own discriminator reject the data outright?

    A branch of a discriminated union pins one REQUIRED enum property -- `tool`
    on the action union, `op` on the seventeen-way `ops` union -- and a branch
    whose pin does not match the value sent is not talking about the call the
    model made. Its errors say "that name is wrong"; the matched branch's say
    "you left out `name`". Only the second is actionable.

    DERIVED FROM THE SCHEMA, not from the shape of an error string. This test
    used to be `".tool:" in e`, a literal key name, so it worked on the one
    union it was written for and silently inverted on every other: no branch of
    `ops` yields a `.tool:` error, so ALL seventeen counted as matched and
    `min(key=len)` picked the branch with the fewest required arguments --
    `dedupe`. `{"op": "derive", "expression": "a/b"}`, which is missing only
    `name`, was reported as "value 'derive' not in enum ['dedupe']", telling the
    model the one thing it had right was wrong, on `transform_data`, the loop's
    busiest structured tool.

    REQUIRED enum properties only, and only ones actually present in the data.
    An optional enum (`direction`, `comparator`) is a value constraint, not a
    discriminator: a bad `direction` must be REPORTED as a bad direction, not
    used to rule out the only branch that has one. And a call that omits the
    discriminator entirely rules nothing out, which leaves `min(key=len)` to
    pick -- the same fail-open this has always had.
    """
    if not isinstance(data, dict):
        return False
    return any(name in data and data[name] not in enum
               for name, enum in _discriminators(branch).items())


def _no_such_member(data: Any, branches: list[dict[str, Any]], path: str) -> list[str]:
    """The error for a discriminator value NO branch admits, naming them all.

    When every branch is ruled out, `min(key=len)` is choosing between messages
    that are all about some other branch's identity, and the one it picks reads
    as the whole truth: `{"op": "frobnicate"}` came back "value 'frobnicate' not
    in enum ['dedupe']", which is a one-member enum describing one branch of
    seventeen. A model repairing against that learns the only operation is
    `dedupe`.

    So the union of the enums is reported instead -- "the message names the
    tools that do exist", which is what the branch-selection comment below has
    always claimed it did. Only for a value in NO branch's enum: a value some
    branch admits is not what ruled that branch out.
    """
    if not isinstance(data, dict):
        return []
    allowed: dict[str, list] = {}
    for branch in branches:
        for name, enum in _discriminators(branch).items():
            merged = allowed.setdefault(name, [])
            merged.extend(v for v in enum if v not in merged)
    return [
        path + "." + str(name) + ": value " + repr(data[name])
        + " not in enum " + str(enum)
        for name, enum in allowed.items()
        if name in data and data[name] not in enum
    ]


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
        matched = [found for branch, found in zip(branches, per)
                   if not _discriminated_out(data, branch)]
        unknown = _no_such_member(data, branches, path) if not matched else []
        errors.extend(unknown or min(matched or per, key=len))

    for branch in (schema.get("allOf") or []):
        if isinstance(branch, dict):
            errors.extend(validate(data, branch, path))

    # THE VALIDATOR MAY NOT CONTRADICT THE ENGINE. A free-form map travels as an
    # array of {column, value} pairs because the closed-object wire profile
    # cannot carry an object whose keys are data -- but `pairs_to_mapping` is
    # explicit that "a provider that can carry a real map still sends a dict,
    # and this must not mangle it", and `data_engine._need_mapping` accepts both
    # shapes for exactly that reason. Rejecting the dict here would refuse, at
    # no cost to the provider, a payload the executor runs happily: `agg`,
    # `map`, `selectors` and `args` all arrive either way. The wire schema is
    # left alone -- it still asks for pairs, which is the shape every provider
    # can express -- and only the local check stops disagreeing with the code.
    if isinstance(data, dict) and is_mapping_schema(schema):
        return errors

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

    # `null` IS A TYPE, AND AN ENUM DOES NOT KNOW IT. `enum` is checked
    # independently of `type`, so a nullable enum -- `{"type": ["string",
    # "null"], "enum": [...]}`, which is what `agent_loop._nullable` produces
    # for an optional argument -- ADVERTISED null on the wire and then rejected
    # it here. A strict decoder emits the null the schema offered and the call
    # dies locally, and `_with_repair_turn` says "use null instead", steering
    # the model into the same rejection again: a loop, out of a pairing that is
    # always an authoring slip and never a real constraint. `_nullable` now
    # admits `None` into the enum as well, so this is the backstop for any
    # other schema that pairs the two -- it fails OPEN, because the alternative
    # is refusing a value we told the provider to send.
    if "enum" in schema and data not in schema["enum"] and not (
        data is None and "null" in (types if isinstance(types, list) else [types])
    ):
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


#: Required properties that may be filled with `""` AFTER EVERY REPAIR TURN HAS
#: BEEN SPENT, rather than failing the whole call.
#:
#: One member, and the test for membership is strict: the field must carry no
#: execution meaning, so filling it invents nothing the model could have been
#: asked for. `thought` is commentary -- every consumer in the loop already
#: reads it as `action.get("thought") or ""` -- and the harness cannot act on it
#: either way. `answer` is NOT here and must not be: an empty answer is a finish
#: that finished nothing. Neither is any tool argument; `path` filled with `""`
#: is the fabrication this module's header forbids.
LAST_RESORT_FILLABLE = frozenset({"thought"})

_MISSING_REQUIRED = re.compile(r"missing required property '([^']+)'\s*$")


def last_resort_fill(
    data: Any, errors: list[str], schema: dict[str, Any]
) -> tuple[Any, list[str]]:
    """Take the action anyway when the only thing still missing is commentary.

    WHY THIS IS NOT THE DEFAULT-FILLING THIS MODULE FORBIDS. The header rule --
    "filling a missing required field from a schema default manufactures a value
    the model never produced" -- is about ARGUMENTS, and it holds: a `path` the
    model did not choose sends the harness to a file nobody asked for. `thought`
    is the one required property that decides nothing. `""` is not a value
    invented on the model's behalf, it is the true record that none was given.

    WHY IT RUNS LAST AND NOT FIRST. `agent_loop._forbid_empty_strings` requires
    a non-empty `thought` because of a measured failure -- BLADE `reading` on
    gpt-oss-20b, twenty-five steps every one carrying `thought: ""`, 337,035
    tokens to profile one file. Accepting an absent thought on sight would hand
    that state back for free. So the repair turn still fires, the model is still
    told what it violated, and only a model that STILL will not write one gets
    its action taken. The alternative it replaces is worse in both directions:
    the run ended at `schema_failure`, and the degenerate-action guards never
    got to see the behaviour they exist to judge.

    Returns `(data, errors)` unchanged unless every outstanding violation is a
    missing member of `LAST_RESORT_FILLABLE`.
    """
    if not errors or not isinstance(data, dict):
        return data, errors
    names = []
    for error in errors:
        found = _MISSING_REQUIRED.search(error)
        if not found or found.group(1) not in LAST_RESORT_FILLABLE:
            return data, errors
        names.append(found.group(1))
    # NO RE-VALIDATION, and mutation testing is why. One was written here to
    # catch a fill that introduced a SECOND violation -- but every such
    # violation is already in `errors`, where the loop above short-circuits on
    # it, so the only thing a re-check could ever report is the `minLength` this
    # function exists to override. It rejected nothing and both mutants of it
    # survived. A guard that cannot fire is not insurance, it is a claim that
    # something is being checked.
    filled = dict(data)
    for name in names:
        filled[name] = ""
    return filled, []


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
