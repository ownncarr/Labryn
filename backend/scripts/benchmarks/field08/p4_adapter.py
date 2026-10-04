"""CLAIM D, and what it turned into: the model ADAPTER, not the capability flag.

THE BRIEFED CLAIM was that `supports_tools=false` may lock Labrynn into a
weaker prompt mode too aggressively. ARM 1 measures that and REFUTES it on the
real default model. ARM 2 reports what was found while looking: every call
through the default client raises before the request leaves the process.

ARM 1 -- the flag.
  * where it is read, and what reading it False costs;
  * whether the live workspace holds it False for `openai/gpt-oss-20b`;
  * whether a demotion is sticky, and in which direction;
  * which real provider error strings get past the four guards in `_demote`.
    The strings are REAL: they are harvested from the repository's own recorded
    wordings and from the live store's `runs.error` column, never invented, and
    `record_unsupported` is replaced by a RECORDER so nothing is written.

ARM 2 -- the adapter. `DirectOpenAICompatibleChatModel` is the client for every
OpenAI-compatible host, which is every host Labrynn ships with. It declares its
fields with `pydantic.v1.Field` while its base class is a pydantic-v2 model, so
the defaults are never resolved and `tool_defs` is a `FieldInfo` object. No key,
no network and no provider are needed to measure this: the failure is in
encoding the request body.

Usage:  python scripts/benchmarks/field08/p4_adapter.py [out.json]
        python scripts/benchmarks/field08/p4_adapter.py --demo
"""
from __future__ import annotations

import json
import os
import pathlib
import sqlite3
import sys

sys.path.insert(0, os.getcwd())


# ---------------------------------------------------------------------------
# ARM 1 -- the capability flag
# ---------------------------------------------------------------------------

#: Error strings a provider has actually produced, each with where it is on
#: record. NOT invented: a probe that feeds `_demote` strings nobody has seen
#: measures its own imagination. The last two are the ones the guards exist for.
REAL_ERRORS = {
    "groq_tool_name": (
        "Upstream error from Groq: Tool call validation failed: attempted to "
        "call tool 'read_file' which was not in request.tools",
        "client.py:_NOT_ABOUT_THE_MODEL, measured on BLADE `reading`",
    ),
    "groq_no_tool_call": (
        "Upstream error from Groq: Tool choice is required, but model did not "
        "call a tool",
        "client.py:_NOT_ABOUT_THE_MODEL, 12 of the first 15 of a 62-run sample",
    ),
    "context_openai": (
        "This model's maximum context length is 8192 tokens. However, you "
        "requested 10000 tokens. (invalid_request_error)",
        "client.py:_CONTEXT_ERRORS, openai / vLLM / azure wording",
    ),
    "rate_limit": (
        "Error code: 429 - rate_limit_exceeded",
        "client.py:_RATE_LIMIT_ERRORS",
    ),
    "auth_401": (
        "Error code: 401 - invalid_api_key (invalid_request_error)",
        "client.py:_AUTH_ERRORS",
    ),
    "auth_broad_with_feature": (
        "403 - Unauthorized: model does not support tools",
        "client.py:_AUTH_ERRORS_BROAD -- a capability refusal worded as auth",
    ),
    "genuine_capability": (
        "invalid_request_error: tools are not supported for this model",
        "a REAL capability refusal; demoting here is the correct behaviour",
    ),
    # THE ONE THIS PROBE FOUND. Not a provider error at all -- see ARM 2.
    "adapter_fieldinfo": (
        "Object of type FieldInfo is not JSON serializable",
        "llm_factory.py:167 -- the harness's own bug, raised as a call failure",
    ),
}


def arm1_where_read() -> dict:
    """What a False `supports_tools` actually costs, from the code that reads it."""
    from app.engines.llm.capabilities import ModelCapabilities, capabilities_for
    from app.engines.llm.client import _strategy_ladder

    caps_true = ModelCapabilities(provider="p", model="m", supports_tools=True,
                                  supports_response_schema=True,
                                  supports_json_mode=True)
    caps_unknown = ModelCapabilities(provider="p", model="m")
    caps_false = ModelCapabilities(provider="p", model="m", supports_tools=False,
                                   supports_response_schema=True,
                                   supports_json_mode=True)
    live = capabilities_for("openrouter", "openai/gpt-oss-20b")
    return {
        # `openrouter` is in neither _NATIVE_SCHEMA nor _JSON_MODE, so the
        # ladder for the DEFAULT provider is exactly two rungs -- which is why
        # losing one of them is losing half of it.
        "ladder_true": _strategy_ladder(caps_true, "openrouter", True),
        "ladder_unknown": _strategy_ladder(caps_unknown, "openrouter", True),
        "ladder_false": _strategy_ladder(caps_false, "openrouter", True),
        "can_try_unknown_is_true": caps_unknown.can_try("supports_tools"),
        "live_default_model": {
            "provider": "openrouter", "model": "openai/gpt-oss-20b",
            "supports_tools": live.supports_tools,
            "provenance": live.provenance,
            "notes": list(live.notes),
        },
    }


def arm1_stickiness() -> dict:
    """Which way a recorded value can move. Measured on a TEMP store."""
    import tempfile
    import importlib

    tmp = tempfile.mkdtemp(prefix="labrynn-field08-caps-")
    os.environ["LABRYNN_STATE_DIR"] = tmp
    import app.config as cfg
    importlib.reload(cfg)
    import app.engines.llm.capabilities as C
    importlib.reload(C)
    assert tmp in str(cfg.state_root()), "NOT ISOLATED: the caps store is the live one"

    out = {}
    # UNKNOWN -> True -> False: does a positive observation protect the model?
    C.record_supported("prov", "mod", "supports_tools")
    out["after_record_supported"] = C.capabilities_for("prov", "mod").supports_tools
    C.record_unsupported("prov", "mod", "supports_tools", "a rejection")
    out["true_then_unsupported"] = C.capabilities_for("prov", "mod").supports_tools
    # ...and back?
    C.record_supported("prov", "mod", "supports_tools")
    out["false_then_supported"] = C.capabilities_for("prov", "mod").supports_tools
    out["store"] = tmp
    return out


def arm1_demote(live_errors: list[tuple[str, str]]) -> dict:
    """Which strings reach `record_unsupported`. NOTHING IS WRITTEN.

    BOTH GATES, IN THE ORDER `_complete` APPLIES THEM, and the first version of
    this probe had only the second. `_demote` is reached from exactly one place
    (`client.py:1060`) and only when `error.kind == "capability"`, which is
    `_is_capability_error`. Calling `_demote` directly reported that 12 live
    run-level errors ("the step ceiling of 36 was reached", "ungrounded: ...")
    would demote the model -- none of which is ever a call failure or ever
    classified. That number was an artefact of the instrument, which is exactly
    the failure a probe is supposed to catch in the thing it measures.
    """
    import app.engines.llm.client as cl

    written: list[tuple[str, str]] = []

    def recorder(provider, model, feature, error):
        written.append((feature, error[:120]))

    original = cl.record_unsupported
    cl.record_unsupported = recorder  # type: ignore[assignment]
    try:
        rows = []
        cases = [(k, v[0], v[1]) for k, v in REAL_ERRORS.items()]
        cases += [(f"live_store/{src}", msg, "live store runs.error")
                  for src, msg in live_errors]
        for name, detail, where in cases:
            written.clear()
            # GATE 1: does the classifier call this a capability refusal at all?
            classified = cl._is_capability_error(detail.lower())
            if classified:
                cl._demote("openrouter", "openai/gpt-oss-20b", "forced_tool", detail)
            rows.append({
                "case": name,
                "where": where,
                "detail": detail[:140],
                "classifiedCapability": classified,
                "demoted": [f for f, _ in written],
                "wouldWriteSupportsToolsFalse": any(
                    f == "supports_tools" for f, _ in written),
            })
    finally:
        cl.record_unsupported = original  # type: ignore[assignment]
    return {"cases": rows,
            "classifiedCount": sum(1 for r in rows if r["classifiedCapability"]),
            "demotedCount": sum(1 for r in rows if r["wouldWriteSupportsToolsFalse"]),
            "total": len(rows)}


def live_run_errors(limit: int = 12) -> list[tuple[str, str]]:
    """Distinct `runs.error` values from the LIVE store, read `mode=ro`."""
    from scripts.benchmarks.field05.corpus import live_db

    db = live_db()
    conn = sqlite3.connect("file:" + db.as_posix() + "?mode=ro", uri=True)
    seen: dict[str, str] = {}
    for (err,) in conn.execute(
            "SELECT DISTINCT error FROM runs WHERE error IS NOT NULL AND error <> ''"):
        head = str(err).split(":")[0][:40]
        seen.setdefault(head, str(err)[:400])
    conn.close()
    return list(seen.items())[:limit]


# ---------------------------------------------------------------------------
# ARM 2 -- the adapter
# ---------------------------------------------------------------------------

def arm2_adapter() -> dict:
    """Every declared default on the default client, and what one call does.

    NO KEY AND NO NETWORK. The body is JSON-encoded before the socket is
    touched, so a bogus key and an unroutable host are enough -- and a probe
    that needed a real provider could not tell this apart from an outage, which
    is how it has been read as one.
    """
    import pydantic

    from app.engines.llm_factory import (
        DirectOpenAICompatibleChatModel as D, Field as llm_factory_Field,
    )

    m = D(model_name="openai/gpt-oss-20b", api_key="not-a-key",
          base_url="http://127.0.0.1:9")
    declared = {}
    for name in ("model_name", "temperature", "max_tokens", "timeout",
                 "request_kwargs", "tool_defs", "tool_choice_name"):
        v = getattr(m, name, None)
        declared[name] = {
            "type": type(v).__name__,
            "resolved": type(v).__name__ != "FieldInfo",
            "truthy": bool(v),
        }
    failure = ""
    try:
        m.invoke("Reply with exactly: PONG")
    except Exception as exc:                 # the measurement IS the exception
        failure = f"{type(exc).__name__}: {exc}"[:300]

    # AND THE SHAPE `get_llm` ACTUALLY BUILDS, which differs: it passes
    # `request_kwargs`, so that one field resolves and the failure moves one
    # line later, to encoding `tools`. Both are reported because the error TEXT
    # is what a reader of a failed run sees, and the two texts are different.
    as_built = D(model_name="openai/gpt-oss-20b", api_key="not-a-key",
                 base_url="http://127.0.0.1:9",
                 request_kwargs={"extra_body": {"provider": {}}})
    built_failure = ""
    try:
        as_built.invoke("Reply with exactly: PONG")
    except Exception as exc:
        built_failure = f"{type(exc).__name__}: {exc}"[:300]

    return {
        "pydanticVersion": pydantic.VERSION,
        "FieldComesFrom": llm_factory_Field.__module__,
        "baseIsPydanticV2": issubclass(
            __import__("langchain_core.language_models.chat_models",
                       fromlist=["BaseChatModel"]).BaseChatModel,
            pydantic.BaseModel),
        # The comment above the import says the base is "still pydantic-v1
        # shaped in this env". That is the specification; this is the execution.
        "commentHolds": not issubclass(
            __import__("langchain_core.language_models.chat_models",
                       fromlist=["BaseChatModel"]).BaseChatModel,
            pydantic.BaseModel),
        "declaredDefaults": declared,
        "unresolved": sorted(k for k, v in declared.items() if not v["resolved"]),
        "oneCall": failure,
        "oneCallAsGetLlmBuildsIt": built_failure,
        # `if self.tool_defs:` is the line that acts on it, so the truthiness
        # of the unresolved object is the whole mechanism.
        "fieldInfoIsTruthy": bool(m.tool_defs),
    }


def demo() -> None:
    """The adapter check, without the store or the provider. Asserts the defect.

    MUTATION: a model built with `tool_defs` passed EXPLICITLY has a real list,
    so the same class works the moment the default is resolved. That is the
    difference between "this class is wrong" and "this default is wrong".
    """
    from app.engines.llm_factory import DirectOpenAICompatibleChatModel as D

    broken = D(model_name="m", api_key="k", base_url="http://127.0.0.1:9")
    assert type(broken.tool_defs).__name__ == "FieldInfo", (
        "tool_defs now resolves -- the defect is FIXED and this probe is stale")
    assert bool(broken.tool_defs) is True, "an unresolved default that is falsy is harmless"
    fixed = D(model_name="m", api_key="k", base_url="http://127.0.0.1:9", tool_defs=[])
    assert fixed.tool_defs == [], "passing the field explicitly did not help"
    assert bool(fixed.tool_defs) is False
    print("demo ok -- tool_defs default is", type(broken.tool_defs).__name__)


def main() -> None:
    errs = live_run_errors()
    out = {
        "arm1_where_read": arm1_where_read(),
        "arm1_demote": arm1_demote(errs),
        "arm2_adapter": arm2_adapter(),
        # Stickiness LAST: it repoints LABRYNN_STATE_DIR and reloads config.
        "arm1_stickiness": arm1_stickiness(),
    }
    target = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else ""
    if target:
        pathlib.Path(target).write_text(json.dumps(out, indent=1, sort_keys=True),
                                        encoding="utf-8")
        print("wrote " + target)

    w = out["arm1_where_read"]
    print("\n== ARM 1: what reading supports_tools costs")
    for k in ("ladder_true", "ladder_unknown", "ladder_false"):
        print(f"   {k:16s} {w[k]}")
    print("   live default model:", w["live_default_model"])
    s = out["arm1_stickiness"]
    print("\n== ARM 1: stickiness")
    for k in ("after_record_supported", "true_then_unsupported", "false_then_supported"):
        print(f"   {k:26s} {s[k]}")
    d = out["arm1_demote"]
    print(f"\n== ARM 1: {d['classifiedCount']} of {d['total']} real error strings "
          f"classify as a capability refusal; {d['demotedCount']} would write "
          f"supports_tools=False")
    for r in d["cases"]:
        tag = ("DEMOTES" if r["wouldWriteSupportsToolsFalse"]
               else ("guarded" if r["classifiedCapability"] else "unclassified"))
        print(f"   {tag:12s} {r['case']:28s} {r['detail'][:60]}")
    a = out["arm2_adapter"]
    print("\n== ARM 2: the adapter")
    print(f"   pydantic {a['pydanticVersion']}, Field from {a['FieldComesFrom']}, "
          f"base is v2: {a['baseIsPydanticV2']}")
    print(f"   the import comment holds: {a['commentHolds']}")
    print(f"   unresolved defaults: {a['unresolved']}  (truthy: {a['fieldInfoIsTruthy']})")
    print(f"   one call (bare)        -> {a['oneCall']}")
    print(f"   one call (as get_llm)  -> {a['oneCallAsGetLlmBuildsIt']}")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
        raise SystemExit(0)
    main()
