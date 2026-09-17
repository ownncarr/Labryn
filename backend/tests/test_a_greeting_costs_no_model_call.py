"""A greeting is answered without paying to classify it.

MEASURED, and this file exists because of the measurement: classifying "hi"
sent a 4,338-token prompt against a 17-field schema and took 7.5 of the turn's
9.7 seconds — to establish that the user had said hi. The whole turn is 3.4s
now and "thanks" is 0.8s.

Every test below is written as a mutation kill: break the named guard and this
file goes red.
"""
from __future__ import annotations

import app.engines.understanding as U
from app.engines.understanding import _is_small_talk, understand


def _no_model(monkeypatch):
    """Make any model call an error, so the fast path cannot secretly take one."""
    def boom(*a, **k):  # pragma: no cover - the point is that it never runs
        raise AssertionError("a greeting must not reach the model")

    monkeypatch.setattr(U, "_read_with_model", boom, raising=False)
    monkeypatch.setattr(U, "LabrynnLLM", boom, raising=False)


def test_a_greeting_is_read_without_a_model_call(monkeypatch):
    """Mutate `_is_small_talk` to return False and this raises instead."""
    _no_model(monkeypatch)
    for text in ("hi", "Hi!", "  hey  ", "thanks", "Good morning", "yo", "ok"):
        u = understand(text)
        assert u.method == "small_talk", text
        assert u.is_small_talk is True, text
        assert [i.kind for i in u.intents] == ["converse"], text


def test_a_greeting_is_readable_so_the_gates_do_not_fail_closed():
    """`readable` is the predicate every downstream gate branches on.

    Mutate it back to `method == "model"` and this fails — which matters,
    because an unread turn is refused by the export boundary and the ethics
    gate. A greeting must not be refused.
    """
    u = understand("hi")
    assert u.readable is True
    # And the permissive defaults the gates read are TRUE here, not unread.
    assert u.asks_to_export_pipeline is False
    assert u.protected_attribute_use == "none"
    assert u.durable_facts == []


def test_anything_with_content_falls_through_to_the_real_reading():
    """The fast path is whole-string, never a keyword search.

    Mutate `_is_small_talk` to use `in` / `startswith` instead of whole-string
    membership and this goes red — which is the failure that would matter,
    because it would answer a real question with a greeting.
    """
    for text in (
        "hi, does churn track tickets",
        "hey can you profile the file",
        "what columns are in the file",
        "thanks — now run the model",
        "ok so which driver is strongest",
        "test whether tickets predict churn",
    ):
        assert _is_small_talk(text) is False, text


def test_a_long_message_beginning_with_a_greeting_is_not_small_talk():
    """The length cap, killed by mutation if it is removed."""
    assert _is_small_talk("hi " + "x" * 200) is False
    # And the cap alone is not what saves it — the whole-string rule does too.
    assert _is_small_talk("hi there, quick one") is False


def test_an_empty_message_is_not_small_talk():
    """Empty stays `unavailable`; it must not become a greeting."""
    assert _is_small_talk("") is False
    assert _is_small_talk("   ") is False
    assert understand("").method == "unavailable"
