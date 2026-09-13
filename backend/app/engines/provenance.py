"""Why an artifact exists: the turn that asked for it.

The gap this closes
-------------------
`consent.gate` already decides, for every model and every pipeline, whether the
user actually asked for it -- and carries the granting sentence on
`Decision.ask` so a note can quote what was asked rather than merely assert it.
Then the decision was used to branch and dropped.

So nothing anywhere linked an artifact back to the request that caused it. Six
months later a workspace holds four models and there is no way, from the store,
to tell the one the user asked for from the one a run built on its own
initiative -- which is precisely the distinction the whole consent gate exists
to draw. The prompt could not show it, the /models page could not show it, and
the user could not audit it.

This is a stamp, not a subsystem: one dict, written onto the payload the caller
was already about to save. Artifacts are stored as JSON blobs, so it needs no
migration and rows written before it simply have no `provenance` key.

The reading rule, which matters more than the writing
-----------------------------------------------------
`userAsked` is TRI-STATE. True means a gate granted it against a real request.
False means a gate ran and found no request. None -- the case for every row
written before this existed -- means nobody recorded it, and must never be
rendered as False. "We did not record whether you asked" and "you did not ask"
are opposite facts about an artifact, and only one of them is a reason to
distrust it.
"""
from __future__ import annotations

import time
from typing import Any, Optional

#: Longest slice of the user's own words kept on the stamp. Enough to recognise
#: the request; not so much that a store row becomes a transcript.
_ASK_CHARS = 200


def stamp(
    payload: dict[str, Any],
    *,
    step: Optional[int] = None,
    run_id: str = "",
    decision: Any = None,
    tool: str = "",
) -> dict[str, Any]:
    """Record why this artifact exists. Mutates and returns `payload`.

    `decision` is a `consent.Decision` when one was taken. When it is None the
    stamp still records WHEN and by WHAT, and leaves `userAsked` unset -- an
    artifact created on a path with no gate has genuinely unknown consent, and
    guessing either way here would put a fact in the store that nothing
    measured.
    """
    prov: dict[str, Any] = {"createdAt": time.time()}
    if step is not None:
        prov["createdAtStep"] = int(step)
    if run_id:
        prov["createdByRunId"] = run_id
    if tool:
        prov["createdByTool"] = tool

    if decision is not None:
        granted = getattr(decision, "granted", None)
        if granted is not None:
            prov["userAsked"] = bool(granted)
        ask = str(getattr(decision, "ask", "") or "").strip()
        if ask:
            # The user's own words, so the record quotes the request instead of
            # asserting that one existed.
            prov["ask"] = ask[:_ASK_CHARS]
        state = getattr(decision, "state", None)
        if state is not None:
            prov["consentState"] = getattr(state, "value", str(state))

    payload["provenance"] = prov
    return payload


def user_asked(payload: Any) -> Optional[bool]:
    """Tri-state: True asked, False gated and not asked, None never recorded."""
    if not isinstance(payload, dict):
        return None
    prov = payload.get("provenance")
    if not isinstance(prov, dict):
        return None
    value = prov.get("userAsked")
    return bool(value) if isinstance(value, bool) else None


def describe(payload: Any) -> str:
    """One clause for a prompt or a UI. Empty when nothing was recorded."""
    asked = user_asked(payload)
    prov = (payload or {}).get("provenance") if isinstance(payload, dict) else None
    step = (prov or {}).get("createdAtStep")
    where = f" at step {step}" if step else ""
    if asked is True:
        quoted = (prov or {}).get("ask")
        return f'you asked for this{where}' + (f': "{quoted}"' if quoted else "")
    if asked is False:
        return f"built without an explicit ask{where}"
    return f"created{where}" if step else ""
