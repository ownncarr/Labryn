"""What the credit is, what has been spent, and what the rest buys.

THREE NUMBERS OF THREE DIFFERENT KINDS, and the endpoint says which is which
rather than letting a UI line them up as one row of equals:

  * The BALANCE is REPORTED. OpenRouter's `/credits` returns `total_credits`
    and `total_usage` for this key, so the credit is not a figure the operator
    typed and not one the harness inferred -- it is the provider's own number,
    account-wide and surviving restarts. `PROVIDER_CREDIT_USD` remains only as
    a fallback for a provider that reports no balance.

  * The PRICE is FETCHED, from the public catalogue, for the model id this
    backend is configured to call. Hardcoding $0.03/$0.13 would be right today
    and silently wrong the first time a price moves -- and a wrong price here
    does not look wrong, it looks like a budget.

  * TOKENS are DERIVED, by dividing dollars by a rate. Every such figure
    carries how its rate was obtained, because a token count is only as good as
    the input/output mix behind it: for gpt-oss-20b the two prices differ by
    4.3x, so $10 is 333M tokens of pure input and 77M of pure output. The
    bounds are returned alongside the blended figure for that reason.

THE BLEND IS MEASURED, NOT ASSUMED. The split comes from this backend's own
recorded traffic and falls back to a stated assumption only when nothing has
been recorded yet; `blendSource` reports which. Verified against OpenRouter's
own dashboard at 18 requests: blended $0.04/1M, matching this calculation.

TOKENS USED IS THE PROCESS LEDGER, NOT THE ACCOUNT. `LEDGER` counts tokens
straight off each provider response, which is the only place an exact token
count exists -- the account API reports dollars. It resets when the backend
does, and `sinceBackendStart` says so instead of implying a lifetime total.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.request
from typing import Any, Optional

from fastapi import APIRouter

from app.config import settings

logger = logging.getLogger("labrynn.api.usage")

router = APIRouter(tags=["usage"])

_CATALOGUE_URL = "https://openrouter.ai/api/v1/models"
_CREDITS_URL = "https://openrouter.ai/api/v1/credits"

#: Prices move on the order of weeks and a pricing fetch must never sit in
#: front of a dashboard poll. Six hours catches a change within a working day.
_CATALOGUE_TTL_SECONDS = 6 * 3600
#: The balance moves with every call, so it is cached only long enough to keep
#: a polling panel from making one upstream request per render.
_CREDITS_TTL_SECONDS = 60
_TIMEOUT_SECONDS = 8

#: What the mix is assumed to be before this process has sent anything. An
#: agent turn resends its whole transcript and emits one action, so it is
#: heavily input-dominated. Stated as a constant precisely so the endpoint can
#: NAME it as an assumption in `blendSource` rather than bury it in a sum.
_ASSUMED_INPUT_SHARE = 0.9

_lock = threading.Lock()
_cache: dict[str, dict[str, Any]] = {
    "catalogue": {"at": 0.0, "value": None},
    "credits": {"at": 0.0, "value": None},
}


def _cached(name: str, ttl: float, fetch) -> tuple[Any, str]:
    """`fetch()` at most once per `ttl`. Returns (value, error).

    STALE BEATS NOTHING, but only when announced. A price from six hours ago is
    a usable figure; a silently absent one turns the panel into blanks on a
    flaky network, which reads as "you have no credit".
    """
    with _lock:
        slot = _cache[name]
        if slot["value"] is not None and (time.time() - slot["at"]) < ttl:
            return slot["value"], ""
        stale = slot["value"]
    try:
        value = fetch()
    except Exception as e:
        logger.warning("%s unavailable: %s", name, e)
        if stale is not None:
            return stale, f"{name} unavailable ({e.__class__.__name__}); showing last known"
        return None, f"{name} unavailable: {e.__class__.__name__}"
    with _lock:
        _cache[name] = {"at": time.time(), "value": value}
    return value, ""


def _get_json(url: str, auth: bool = False) -> Any:
    headers = {"User-Agent": "labrynn-harness/0.1"}
    if auth:
        headers["Authorization"] = f"Bearer {settings.OPENROUTER_API_KEY}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=_TIMEOUT_SECONDS) as r:
        return json.loads(r.read().decode("utf-8", errors="replace"))


def _fetch_catalogue() -> dict[str, Any]:
    """The SHARED board, not a second copy of it.

    The budget needs a model's context window and this panel needs its price,
    and both are fields of the same catalogue entry. Two fetchers would mean two
    caches with two expiries answering about the same model -- so there is one,
    and it lives beside the budgeting code that cannot function without it.
    """
    from app.engines.llm import openrouter_catalogue as board

    by_id = board.catalogue()
    if not by_id:
        raise ValueError("catalogue unavailable")
    return by_id


def _fetch_credits() -> dict[str, Any]:
    return (_get_json(_CREDITS_URL, auth=True) or {}).get("data") or {}


def _price(model: Optional[dict[str, Any]]) -> tuple[Optional[float], Optional[float]]:
    """(usd per input token, usd per output token). None when unpriced."""
    if not model:
        return None, None
    pricing = model.get("pricing") or {}
    try:
        return (float(pricing.get("prompt") or 0) or None,
                float(pricing.get("completion") or 0) or None)
    except (TypeError, ValueError):
        return None, None


def _tokens(usd: Optional[float], rate: Optional[float]) -> Optional[int]:
    """Dollars at a per-token rate. None whenever either half is unknown --
    never 0, which a gauge would render as an empty tank."""
    if not usd or not rate:
        return None
    return int(usd / rate)


@router.get("/usage")
def read_usage() -> dict[str, Any]:
    from app.engines.llm import LEDGER

    totals = LEDGER.all_totals()
    inp = sum(u.input_tokens for u in totals.values())
    out = sum(u.output_tokens for u in totals.values())
    cache_read = sum(u.cache_read_tokens for u in totals.values())
    calls = sum(u.calls for u in totals.values())
    # An aggregate is only measured if every part was -- the rule
    # `TokenUsage.__add__` applies, restated because this sum is built by hand.
    measured = bool(totals) and all(u.measured for u in totals.values())

    model_id = settings.DEFAULT_MODEL
    is_openrouter = "/" in model_id and bool(settings.OPENROUTER_API_KEY)

    by_id, catalogue_error = _cached("catalogue", _CATALOGUE_TTL_SECONDS, _fetch_catalogue)
    price_in, price_out = _price((by_id or {}).get(model_id))

    credits, credits_error = ((None, "") if not is_openrouter else
                              _cached("credits", _CREDITS_TTL_SECONDS, _fetch_credits))

    # THE BALANCE: the provider's own figure when it has one, the operator's
    # stated number only as a fallback. `source` is returned so the UI never
    # has to guess which it is showing.
    if credits and credits.get("total_credits") is not None:
        credit_usd = float(credits.get("total_credits") or 0)
        spent_usd = float(credits.get("total_usage") or 0)
        balance_source = "provider"
    else:
        credit_usd = float(settings.PROVIDER_CREDIT_USD or 0)
        # Derived from tokens rather than reported: only valid this process.
        spent_usd = ((inp * price_in + out * price_out)
                     if (price_in and price_out) else 0.0)
        balance_source = "stated" if credit_usd else "unknown"
    remaining_usd = max(0.0, credit_usd - spent_usd) if credit_usd else None

    # THE MIX this backend actually runs at, when it has run at all.
    if inp + out > 0:
        input_share, blend_source = inp / (inp + out), "measured"
    else:
        input_share, blend_source = _ASSUMED_INPUT_SHARE, "assumed"

    blended = (price_in * input_share + price_out * (1 - input_share)
               if (price_in and price_out) else None)

    return {
        "model": model_id,
        "provider": "openrouter" if is_openrouter else "",
        "errors": [e for e in (catalogue_error, credits_error) if e],

        # 1. WHAT THE CREDIT BUYS, and what is left of it.
        "credit": {
            "totalUsd": credit_usd or None,
            "spentUsd": spent_usd or None,
            "remainingUsd": remaining_usd,
            "source": balance_source,
            "totalTokens": _tokens(credit_usd, blended),
            "remainingTokens": _tokens(remaining_usd, blended),
            # The two pure cases. The blended figure is only as good as the
            # mix; these are the bounds it sits between.
            "allInputTokens": _tokens(credit_usd, price_in),
            "allOutputTokens": _tokens(credit_usd, price_out),
        },

        # 2. WHAT HAS BEEN SPENT.
        #
        # TWO SCOPES, because neither alone is the answer. The LEDGER counts
        # exact tokens off each provider response, but only for this process --
        # a restart zeroes it. The ACCOUNT knows every token ever spent on this
        # key, but reports dollars, so its token figure has to be divided back
        # out of the blended rate and is an estimate by construction.
        #
        # Showing only the ledger is what put "used 0" beside "$0.0077 spent"
        # on the panel: two true numbers that contradict each other because one
        # was account-wide and the other was not. `accountTokens` is the one a
        # reader means by "how many have I used"; `totalTokens` is what this
        # session can prove. (Checked: $0.007718 / $0.04 per 1M = 193k, against
        # 194k on the provider's own dashboard.)
        "used": {
            "inputTokens": inp,
            "outputTokens": out,
            "totalTokens": inp + out,
            "cacheReadTokens": cache_read,
            "cacheHitRate": (cache_read / inp) if inp else None,
            "calls": calls,
            "measured": measured,
            "sinceBackendStart": True,
            "accountTokens": _tokens(spent_usd, blended),
            "accountTokensEstimated": True,
        },

        # 3. WHAT A TOKEN COSTS, fetched for this exact model id.
        "pricing": {
            "inputPerMillionUsd": None if price_in is None else price_in * 1e6,
            "outputPerMillionUsd": None if price_out is None else price_out * 1e6,
            "blendedPerMillionUsd": None if blended is None else blended * 1e6,
            "inputShare": input_share,
            "blendSource": blend_source,
            "priced": bool(price_in and price_out),
        },
    }
