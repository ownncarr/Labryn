"""The client for every OpenAI-compatible host could not encode a request.

FOUND BY THE FIELD AUDITOR, reproduced here offline with no key and no network.

`llm_factory` imported `Field` from `pydantic.v1` under a comment ASSERTING the
base class was v1-shaped:

    try:  # LangChain's BaseChatModel is still pydantic-v1 shaped in this env.
        from pydantic.v1 import Field

The assertion was false on the installed versions — langchain_core 1.6.2 /
pydantic 2.13.5, where `issubclass(BaseChatModel, pydantic.BaseModel)` is True.
A v2 model never evaluates a v1 `Field`, so `tool_defs` resolved to a literal

    FieldInfo(default=PydanticUndefined, default_factory=<class 'list'>)

which is TRUTHY. `if self.tool_defs:` therefore fired, `body["tools"]` got the
FieldInfo, and `httpx.post(..., json=body)` raised

    TypeError: Object of type FieldInfo is not JSON serializable

on EVERY call through `DirectOpenAICompatibleChatModel` — the client used for
OpenRouter and the default `openai/gpt-oss-20b`. Every provider-ladder rung
failed identically, because even the no-tools path encoded the truthy default.
No acceptance criterion could be exercised as the tree shipped.

WHY A COMMENT CAUSED IT, which is the generalisable part: the import DESCRIBED
the environment instead of ASKING it. A comment that asserts a fact about the
installed packages is a comment that can be silently wrong about them after an
upgrade, and nothing here failed loudly — the FieldInfo was truthy, so the bug
looked like a provider error at the far end of an HTTP call.

THESE TESTS ARE SHAPE TESTS, NOT VERSION TESTS. They pin the two things that
must hold whichever pydantic is installed: the default is an empty LIST, and a
request body survives `json.dumps`. A test asserting "pydantic v2 is installed"
would re-create the original defect in the test suite.
"""
from __future__ import annotations

import json

import pytest


@pytest.fixture()
def client():
    from app.engines.llm_factory import DirectOpenAICompatibleChatModel

    return DirectOpenAICompatibleChatModel(
        model_name="some/model", api_key="k", base_url="https://example.invalid/v1")


def test_the_tool_list_defaults_to_an_empty_list_not_a_field_object(client):
    """The defect, at its smallest. `FieldInfo` is truthy and unserialisable;
    `[]` is neither."""
    assert isinstance(client.tool_defs, list), (
        f"tool_defs is {type(client.tool_defs).__name__}, so the declared "
        "default was never evaluated by the base model"
    )
    assert client.tool_defs == []
    assert not client.tool_defs, (
        "the empty default is TRUTHY, so the no-tools path will still encode it"
    )


def test_a_request_body_survives_json_encoding(client, monkeypatch):
    """END TO END, offline: the exact call that used to raise.

    `httpx.post` is replaced with a double that performs the `json.dumps` the
    real transport performs, so this fails for the original reason rather than
    for a mocked one.
    """
    import httpx
    from langchain_core.messages import HumanMessage

    seen: dict = {}

    class _Response:
        status_code = 200
        text = "{}"

        def json(self):
            return {"choices": [{"message": {"content": "ok"}}]}

        def raise_for_status(self):
            return None

    def fake_post(url, **kw):
        seen["body"] = kw.get("json")
        json.dumps(kw.get("json"))  # the line that raised TypeError
        return _Response()

    monkeypatch.setattr(httpx, "post", fake_post)
    result = client._generate([HumanMessage(content="hi")])

    assert result.generations[0].message.content == "ok"
    assert "messages" in seen["body"] and "model" in seen["body"]
    assert "tools" not in seen["body"], (
        "an empty tool list must be OMITTED, not sent as an empty array or a "
        "field object — the original defect was exactly this key being present"
    )


def test_declared_tools_still_reach_the_body():
    """NON-VACUITY. The fix must not make `tools` unreachable — a client that
    can never send tools passes the test above for the wrong reason."""
    import httpx
    from langchain_core.messages import HumanMessage

    from app.engines.llm_factory import DirectOpenAICompatibleChatModel

    tools = [{"type": "function", "function": {"name": "t", "parameters": {}}}]
    model = DirectOpenAICompatibleChatModel(
        model_name="some/model", api_key="k",
        base_url="https://example.invalid/v1", tool_defs=tools)
    assert model.tool_defs == tools

    seen: dict = {}

    class _Response:
        status_code = 200
        text = "{}"

        def json(self):
            return {"choices": [{"message": {"content": "ok"}}]}

        def raise_for_status(self):
            return None

    def fake_post(url, **kw):
        seen["body"] = kw.get("json")
        json.dumps(kw.get("json"))
        return _Response()

    real_post = httpx.post
    httpx.post = fake_post
    try:
        model._generate([HumanMessage(content="hi")])
    finally:
        httpx.post = real_post

    assert seen["body"].get("tools") == tools


def test_the_import_asks_the_base_class_rather_than_asserting_about_it():
    """THE ROOT, pinned so the next upgrade cannot silently undo it.

    The defect was a comment describing the environment. The guard is that the
    decision READS `BaseChatModel`, so it is correct in either environment
    without anyone having to remember to revisit a sentence.
    """
    import inspect

    from app.engines import llm_factory

    head = inspect.getsource(llm_factory)[:4000]
    assert "issubclass(BaseChatModel" in head, (
        "the Field import no longer decides from the base class, so it is back "
        "to asserting which pydantic shape is installed"
    )
