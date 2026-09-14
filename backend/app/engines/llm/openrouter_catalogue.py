"""OpenRouter's model board, fetched once and shared.

ONE OWNER FOR ONE FACT. Two places in this codebase need what OpenRouter knows
about a model -- the budget needs its context window, the usage panel needs its
price -- and both are in the same payload. Fetching it twice would mean two
caches with two expiries reporting two answers about the same model, which is
the drift this file exists to prevent.

WHY IT IS NEEDED AT ALL. `llm/capabilities.py` holds a vendored table keyed on
provider and model id, and it has no entry for any `vendor/model` id. So every
OpenRouter model resolved to `max_input_tokens=None`, `detect_window` fell to
its conservative 32,000, and a run on gpt-oss-20b -- a 131,072-token model --
was budgeted for 24% of its own context. Every sub-budget is a fraction of that
window, so recall, affordances and compaction were all sized for a quarter of
the room actually available.

A HAND-MAINTAINED TABLE WOULD NOT HAVE FIXED IT. OpenRouter lists 445 models
and adds more weekly; any list written here is wrong by the time it ships. The
board is the authority on its own models, so the board is what gets asked.

NEVER GUESSES. An unreachable catalogue returns None and the caller keeps its
conservative default -- inventing a window from a model name is how a run walks
into a truncated prompt believing it had room.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.request
from typing import Any, Optional

logger = logging.getLogger("labrynn.llm.catalogue")

_URL = "https://openrouter.ai/api/v1/models"
#: Model specs move on the order of weeks. Six hours catches a change within a
#: working day without putting a network call in front of routine budgeting.
_TTL_SECONDS = 6 * 3600
#: Short, because this sits on the path of the FIRST call of a run. A slow
#: catalogue must cost a conservative window, never a stalled run.
_TIMEOUT_SECONDS = 6

_lock = threading.Lock()
_state: dict[str, Any] = {"at": 0.0, "by_id": None}


def catalogue(*, refresh: bool = False) -> dict[str, dict[str, Any]]:
    """`{model_id: model}`. Empty dict when the board cannot be reached."""
    with _lock:
        cached = _state["by_id"]
        fresh = cached is not None and (time.time() - _state["at"]) < _TTL_SECONDS
        if fresh and not refresh:
            return cached

    try:
        req = urllib.request.Request(_URL, headers={"User-Agent": "labrynn-harness/0.1"})
        with urllib.request.urlopen(req, timeout=_TIMEOUT_SECONDS) as r:
            body = json.loads(r.read().decode("utf-8", errors="replace"))
        by_id = {m["id"]: m for m in (body.get("data") or []) if m.get("id")}
        if not by_id:
            raise ValueError("catalogue returned no models")
    except Exception as e:
        logger.warning("OpenRouter catalogue unavailable: %s", e)
        with _lock:
            # STALE BEATS NOTHING. A six-hour-old context window is still the
            # right number; falling back to 32,000 on a flaky network would
            # shrink a live run's budget for a reason unrelated to the model.
            return _state["by_id"] or {}

    with _lock:
        _state.update(at=time.time(), by_id=by_id)
    return by_id


def model(model_id: str) -> Optional[dict[str, Any]]:
    return catalogue().get(str(model_id or "")) or None


def window_tokens(model_id: str) -> Optional[int]:
    """The model's context length, or None if the board does not say.

    None rather than a default: the caller already has a conservative one, and
    a number invented here would be indistinguishable from a measured one by
    the time it reached a budget.
    """
    entry = model(model_id)
    if not entry:
        return None
    value = entry.get("context_length")
    return value if isinstance(value, int) and value > 0 else None


def max_output_tokens(model_id: str) -> Optional[int]:
    """The per-call completion cap, when the board states one.

    Read from `top_provider`, which is where OpenRouter reports the limit that
    actually applies rather than the largest any endpoint allows.
    """
    entry = model(model_id)
    if not entry:
        return None
    value = (entry.get("top_provider") or {}).get("max_completion_tokens")
    return value if isinstance(value, int) and value > 0 else None


def pricing(model_id: str) -> tuple[Optional[float], Optional[float]]:
    """(usd per input token, usd per output token). (None, None) if unpriced."""
    entry = model(model_id)
    if not entry:
        return None, None
    p = entry.get("pricing") or {}
    try:
        return (float(p.get("prompt") or 0) or None,
                float(p.get("completion") or 0) or None)
    except (TypeError, ValueError):
        return None, None
