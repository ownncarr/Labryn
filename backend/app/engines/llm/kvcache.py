"""An OPTIONAL prefix cache. It is performance state, and it is never evidence.

THE BOUNDARY, WHICH IS THE WHOLE DESIGN. Labrynn's canonical memory is the
SQLite store and the run graph. This module stores CACHE METADATA -- provider,
model, prefix hash, source block ids, expiry, token counts -- and nothing else.
It is not the memory system, it is not a second place a fact can live, and no
claim can cite it.

WHY THAT IS ENFORCED BY SHAPE RATHER THAN BY DISCIPLINE. This codebase's
dominant defect is a fact written in two places, one of which is the truth and
the other of which is what the system acts on; it has been found at least eight
times in two days. A cache that can be read back as content IS that defect with
a schema. So three properties hold structurally, and each has a test:

  1. NO TEXT ENTERS THE MODULE'S STORAGE. `prepare_prefix` hashes its blocks
     and keeps the hashes. `PrefixHandle` has no field that can hold a block,
     the `prefixes` table has no column that can, and `_block_id` sanitises the
     one caller-supplied string (a `Section.label`) down to 32 characters of
     `[A-Za-z0-9_.:-]`. A cache that holds no text can return none.

  2. THE CACHE NEVER ANSWERS. `complete()` has exactly one exit and that exit
     is `llm.complete(...)`. There is no branch that returns a stored response,
     because a prefix cache that returned responses would be a memo table, and
     a memo table IS memory. A hit changes what is SENT, never what comes back.

  3. THE CACHE CANNOT REBUILD A PROMPT. It never holds the blocks, so
     `complete()` takes the `PromptPlan` the CALLER already built and the cache
     can only agree or disagree with it. Disagreement is a miss, not a repair.

WHAT IT DOES NOT RETURN: WINDOW. `demote_finished_reads` gives WINDOW tokens
back (measured 2,246/turn at 32k, 18,724 at 200k -- BUILD_BUDGET). A prefix
cache returns COST and LATENCY and not one token of window; the context ceiling
is physical and a cached prefix still occupies every byte of it. The two are
complementary and neither supersedes the other. If a change here ever appears
to make the demotion unnecessary, the two budgets have been confused.

THE CACHE KEY, AND THE ONE PART SPECIFIC TO THIS HARNESS. model, tokenizer,
provider, system prompt version, TOOL SCHEMA VERSION, context block hashes.
In Labrynn the tool schema version changes WITHIN a run, not only between
releases: `_as_union` emits one branch per REACHABLE tool, and reachability is
recomputed every turn from the workspace. Measured by replaying thirteen
recorded runs through the real loop -- see `ledgers/BUILD_KVCACHE.md` -- every
run had exactly TWO distinct preambles: turn 1, and then turns 2..N byte
identical. So the schema version must be in the key: leave it out and turn 1's
prefix is claimed as a hit on turn 2 under the same key.

INVALIDATION IS A CONSEQUENCE, NOT A CHORE. The key is built from content
hashes, so a changed evidence block, paper or dataset produces a DIFFERENT key
and the stale prefix is simply never named again. `invalidate()` drops the
metadata row; it is not what makes staleness safe.

LOCAL FIRST. The metadata lives wherever `LABRYNN_KV_CACHE_DIR` says, and by
default in `state_root()/kv_cache`. `LABRYNN_KV_CACHE=0` (the default) returns
`NullPrefixCache`, which satisfies the same protocol and still calls the model,
so a run with no cache is a run with no difference.

NOT PER-RUN AMBIENT STATE, DELIBERATELY. The provider call runs inside a
`threading.Thread` (`client._call_with_result_timeout`), and a `ContextVar`
read in a worker thread returns its DEFAULT -- which is how `_RUN_QUARANTINE`
recorded nothing for its entire life while every run reported that it had
routed around nothing. Nothing here is a `ContextVar` or a thread-local; a
handle is a value the caller holds and passes, so it crosses the thread
boundary the way an integer does.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterable, Optional, Protocol, Sequence

logger = logging.getLogger(__name__)

#: How long a prefix record is worth keeping. Provider prefix caches expire in
#: minutes; this only bounds the METADATA, which is the cheap half. A row that
#: outlives the provider's own entry costs one miss, not a wrong answer.
DEFAULT_TTL_SECONDS = 24 * 3600

#: The floor used only when the capability registry has no per-model opinion.
#: Every provider with a documented minimum states one around 1,024 tokens, and
#: `capabilities.min_cacheable_prefix_tokens` already carries the real figure.
FALLBACK_MIN_PREFIX_TOKENS = 1024

#: The only characters a block id may contain. A `Section.label` arrives from a
#: caller and is the one string this module accepts from outside; everything
#: else it stores it computed itself. Sanitising rather than trusting is what
#: makes "no text is stored" a property of the code instead of a promise about
#: callers.
_ID_SAFE = re.compile(r"[^A-Za-z0-9_.:-]")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _block_id(block: Any) -> str:
    """`label:hash` for one prompt block. The label is sanitised, not trusted.

    `Section` is a `str` subclass carrying a category label, so `getattr` is the
    right reader: a plain `str` block has no label and reports `unlabelled`,
    which is what `PromptPlan.parts()` already calls it.
    """
    label = _ID_SAFE.sub("", str(getattr(block, "label", "unlabelled")))[:32] or "unlabelled"
    return label + ":" + _sha(str(block))


@dataclass(frozen=True)
class PrefixHandle:
    """What a caller holds. Hashes, counts and names -- no prompt text.

    Frozen and plain: it is passed between threads, and anything mutable or
    ambient here would reproduce the `_RUN_QUARANTINE` defect exactly.
    """

    key: str
    provider: str
    model: str
    tokenizer: str
    schema_version: str
    prefix_tokens: int
    block_ids: tuple[str, ...]
    expires_at: float
    #: False when this prefix cannot benefit from a cache at all; `reason` says
    #: why. A handle is still returned, because the caller's code path must not
    #: fork on whether caching is possible -- that fork is this module's job.
    cacheable: bool = True
    reason: str = ""

    @property
    def prefix_hash(self) -> str:
        return _sha("\x1f".join(self.block_ids))


@dataclass(frozen=True)
class CacheStats:
    """MEASURED, never projected.

    `tokens_saved` is the provider's OWN reported `cache_read_tokens`, summed.
    It is NOT the prefix length and it is NOT an estimate: a provider that
    reports nothing yields 0 here, which is the honest answer and the one this
    project has retracted numbers for getting wrong. `measured` says which.
    """

    calls: int = 0
    hits: int = 0
    tokens_saved: int = 0
    tokens_written: int = 0
    input_tokens: int = 0
    cost_saved_usd: Optional[float] = None
    measured: bool = False

    @property
    def hit_rate(self) -> Optional[float]:
        """Cached share of input tokens. None when nothing has been billed yet."""
        return (self.tokens_saved / self.input_tokens) if self.input_tokens else None

    def as_dict(self) -> dict[str, Any]:
        return {
            "calls": self.calls,
            "hits": self.hits,
            "tokensSaved": self.tokens_saved,
            "tokensWritten": self.tokens_written,
            "inputTokens": self.input_tokens,
            "hitRate": self.hit_rate,
            "costSavedUsd": self.cost_saved_usd,
            "measured": self.measured,
        }


class KVCacheProvider(Protocol):
    """The contract. Two implementations: `PrefixCache` and `NullPrefixCache`."""

    def prepare_prefix(
        self,
        context_blocks: Sequence[Any],
        *,
        provider: str,
        model: str,
        schema: Any = None,
        tokenizer: str = "",
    ) -> PrefixHandle: ...

    def complete(
        self,
        handle: PrefixHandle,
        llm: Any,
        new_prompt: Any,
        *,
        schema: Any = None,
        budget: Any = None,
        provider_extra: Optional[dict[str, Any]] = None,
    ) -> Any: ...

    def invalidate(self, handle: PrefixHandle) -> None: ...

    def stats(self, handle: Optional[PrefixHandle] = None) -> CacheStats: ...


# ---------------------------------------------------------------------------
# What the wire actually carries
# ---------------------------------------------------------------------------
#: Per-provider request hint, merged into `provider_extra`.
#:
#: EMPTY IS THE COMMON AND CORRECT CASE, and that is a finding rather than an
#: omission. OpenAI, Google and the OpenAI-compatible aggregators cache a
#: repeated prefix IMPLICITLY -- there is nothing to send, and `PromptPlan`
#: already orders the stable half first and renders it as one SystemMessage, so
#: Labrynn is already shaped for it. Anthropic needs a `cache_control` marker
#: INSIDE a content block, which `provider_extra` (merged into call kwargs)
#: cannot reach; that is named here so nobody reads the empty dict as "nothing
#: to do" -- see the ledger.
#:
#: `custom` is `llm_factory._provider_for`'s name for an operator-supplied
#: `LLM_BASE_URL`, which is how a local llama.cpp or vLLM server is reached.
#: llama.cpp's server takes `cache_prompt`; vLLM's automatic prefix caching is
#: server-side and ignores an unknown field. An unknown key here cannot poison
#: the capability registry: `client._record_unsupported` already refuses to
#: demote a feature when the rejection names a `provider_extra` key.
#:
#: UNVERIFIED ON THIS MACHINE. No provider key of any kind is configured here
#: (checked: OPENROUTER, LLM, ANTHROPIC, OPENAI and GEMINI are all empty), so
#: this row is read from the servers' documented request fields and has NOT
#: been confirmed against a live endpoint.
_REQUEST_HINTS: dict[str, dict[str, Any]] = {
    "custom": {"cache_prompt": True},
}


def request_hint(provider: str) -> dict[str, Any]:
    return dict(_REQUEST_HINTS.get(str(provider or "").strip().lower(), {}))


# ---------------------------------------------------------------------------
# The metadata store
# ---------------------------------------------------------------------------
_COLUMNS = (
    "key", "provider", "model", "tokenizer", "prefix_hash", "block_ids",
    "schema_version", "prefix_tokens", "expires_at",
    "calls", "hits", "cache_read_tokens", "cache_write_tokens", "input_tokens",
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS prefixes (
  key                TEXT PRIMARY KEY,
  provider           TEXT    NOT NULL,
  model              TEXT    NOT NULL,
  tokenizer          TEXT    NOT NULL,
  prefix_hash        TEXT    NOT NULL,
  block_ids          TEXT    NOT NULL,
  schema_version     TEXT    NOT NULL,
  prefix_tokens      INTEGER NOT NULL DEFAULT 0,
  expires_at         REAL    NOT NULL DEFAULT 0,
  calls              INTEGER NOT NULL DEFAULT 0,
  hits               INTEGER NOT NULL DEFAULT 0,
  cache_read_tokens  INTEGER NOT NULL DEFAULT 0,
  cache_write_tokens INTEGER NOT NULL DEFAULT 0,
  input_tokens       INTEGER NOT NULL DEFAULT 0
);
"""


class PrefixStore:
    """Metadata only. Every column is a hash, a name, a count or a timestamp.

    THERE IS NO COLUMN A PROMPT COULD BE WRITTEN INTO, and that is the
    enforcement: the schema above is the boundary, not a convention about what
    callers pass. `block_ids` holds `label:hash` pairs whose label has been
    through `_ID_SAFE` and whose hash is one-way.

    sqlite3 rather than a JSON file because runs overlap, and two of them
    writing one file is a corrupted file. sqlite3 is in the standard library
    and already handles it.

    ONE CONNECTION PER OPERATION, AND THAT IS NOT TIDINESS. The first version
    held one `sqlite3.connect(..., check_same_thread=False)` for the object's
    life, and `test_two_concurrent_runs_do_not_narrow_or_wipe_each_other` broke
    it on the first run with `InterfaceError: bad parameter or other API
    misuse`: `check_same_thread=False` permits cross-thread USE, it does not
    make one connection safe for SIMULTANEOUS use, and every provider call in
    this codebase runs inside its own `threading.Thread`. A connection per
    operation costs microseconds a few times a turn and is correct under WAL
    without a lock this module would then have to hold across a commit.
    """

    def __init__(self, path: Optional[str] = None) -> None:
        self.path = str(path or (default_cache_dir() / "prefixes.db"))
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with self._open() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(_SCHEMA)

    @contextmanager
    def _open(self):
        conn = sqlite3.connect(self.path, timeout=5.0)
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def close(self) -> None:
        """Nothing is held open, so there is nothing to close.

        Kept because callers and tests reasonably expect a store to have one,
        and because a method that quietly does nothing is better than a caller
        reaching for a connection attribute that no longer exists.
        """
        return None

    def upsert(self, handle: PrefixHandle) -> None:
        with self._open() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO prefixes (key, provider, model, tokenizer, "
                "prefix_hash, block_ids, schema_version, prefix_tokens, expires_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (handle.key, handle.provider, handle.model, handle.tokenizer,
                 handle.prefix_hash, json.dumps(list(handle.block_ids)),
                 handle.schema_version, int(handle.prefix_tokens),
                 float(handle.expires_at)),
            )

    def record(self, key: str, *, hit: bool, usage: Any) -> None:
        """Fold ONE call's provider-reported usage into the row.

        Reads `TokenUsage`, which the client already fills from the provider's
        own usage object. A second counter here would be the same fact in two
        places, and the two would disagree first about the call that mattered.
        """
        with self._open() as conn:
            conn.execute(
                "UPDATE prefixes SET calls = calls + 1, hits = hits + ?, "
                "cache_read_tokens = cache_read_tokens + ?, "
                "cache_write_tokens = cache_write_tokens + ?, "
                "input_tokens = input_tokens + ? WHERE key = ?",
                (1 if hit else 0,
                 int(getattr(usage, "cache_read_tokens", 0) or 0),
                 int(getattr(usage, "cache_write_tokens", 0) or 0),
                 int(getattr(usage, "input_tokens", 0) or 0),
                 key),
            )

    def get(self, key: str) -> Optional[dict[str, Any]]:
        with self._open() as conn:
            row = conn.execute(
                "SELECT " + ", ".join(_COLUMNS) + " FROM prefixes WHERE key = ?", (key,)
            ).fetchone()
        return dict(zip(_COLUMNS, row)) if row else None

    def delete(self, key: str) -> None:
        with self._open() as conn:
            conn.execute("DELETE FROM prefixes WHERE key = ?", (key,))

    def purge_expired(self, now: float) -> int:
        with self._open() as conn:
            return conn.execute(
                "DELETE FROM prefixes WHERE expires_at > 0 AND expires_at < ?",
                (now,)).rowcount or 0

    def totals(self) -> dict[str, int]:
        with self._open() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(calls),0), COALESCE(SUM(hits),0), "
                "COALESCE(SUM(cache_read_tokens),0), COALESCE(SUM(cache_write_tokens),0), "
                "COALESCE(SUM(input_tokens),0) FROM prefixes").fetchone()
        return dict(zip(("calls", "hits", "cache_read_tokens",
                         "cache_write_tokens", "input_tokens"), row))


def default_cache_dir():
    """Where the metadata lives. The user chooses; this is only the default.

    `state_root()` is authoritative for operational state and moved out of the
    repository today -- hardcoding the old in-repo path is how a 255-run corpus
    was destroyed once already.
    """
    from pathlib import Path

    override = os.environ.get("LABRYNN_KV_CACHE_DIR", "").strip()
    if override:
        return Path(override)
    from app.config import state_root

    return state_root() / "kv_cache"


# ---------------------------------------------------------------------------
# The two providers
# ---------------------------------------------------------------------------
class NullPrefixCache:
    """The cache being absent, as an object rather than as a branch at each site.

    Every method satisfies `KVCacheProvider`; `complete` calls the model with
    exactly the arguments it was given and adds nothing. A run holding this is
    byte-identical on the wire to a run holding no cache at all, which is the
    property the user asked to be proven rather than asserted.
    """

    enabled = False

    def prepare_prefix(self, context_blocks: Sequence[Any], *, provider: str = "",
                       model: str = "", schema: Any = None,
                       tokenizer: str = "") -> PrefixHandle:
        return PrefixHandle(
            key="", provider=provider, model=model,
            tokenizer=tokenizer or (provider + "/" + model),
            schema_version="", prefix_tokens=0, block_ids=(), expires_at=0.0,
            cacheable=False, reason="cache disabled",
        )

    def complete(self, handle: PrefixHandle, llm: Any, new_prompt: Any, *,
                 schema: Any = None, budget: Any = None,
                 provider_extra: Optional[dict[str, Any]] = None) -> Any:
        return llm.complete(new_prompt, schema=schema, budget=budget,
                            provider_extra=provider_extra)

    def invalidate(self, handle: PrefixHandle) -> None:
        return None

    def stats(self, handle: Optional[PrefixHandle] = None) -> CacheStats:
        return CacheStats()


class PrefixCache:
    """Prefix metadata, plus a per-call record of what the provider ACTUALLY cached."""

    enabled = True

    def __init__(self, store: Optional[PrefixStore] = None, *,
                 ttl_seconds: int = DEFAULT_TTL_SECONDS,
                 now=time.time) -> None:
        self.store = store if store is not None else PrefixStore()
        self.ttl_seconds = int(ttl_seconds)
        self._now = now

    # -- the key -----------------------------------------------------------
    def prepare_prefix(self, context_blocks: Sequence[Any], *, provider: str,
                       model: str, schema: Any = None,
                       tokenizer: str = "") -> PrefixHandle:
        """Describe a prefix. Nothing of `context_blocks` is retained.

        `tokenizer` defaults to `provider/model` because a tokenizer IS a
        function of those two and this codebase has no registry of them; a
        separate constant that never varies would be a config for a value that
        never changes. A caller serving one model through two tokenizers passes
        its own string and the key separates them.
        """
        block_ids = tuple(_block_id(b) for b in context_blocks)
        schema_version = _schema_version(schema)
        tok = tokenizer or (provider + "/" + model)
        key = prefix_key(provider=provider, model=model, tokenizer=tok,
                         block_ids=block_ids, schema_version=schema_version)
        prefix_tokens = _estimate_tokens("\n\n".join(str(b) for b in context_blocks))
        cacheable, reason = self._can_cache(provider, model, prefix_tokens)
        handle = PrefixHandle(
            key=key, provider=provider, model=model, tokenizer=tok,
            schema_version=schema_version, prefix_tokens=prefix_tokens,
            block_ids=block_ids, expires_at=self._now() + self.ttl_seconds,
            cacheable=cacheable, reason=reason,
        )
        try:
            self.store.upsert(handle)
        except Exception:
            # A cache that cannot write its own bookkeeping must not take the
            # run with it. Degrade, log, carry on -- `complete` reaches the
            # model either way.
            logger.warning("prefix cache: could not record %s", key[:12], exc_info=True)
        return handle

    def _can_cache(self, provider: str, model: str, prefix_tokens: int) -> tuple[bool, str]:
        """Ask the capability registry rather than keeping a second table.

        `supports_prompt_caching` and `min_cacheable_prefix_tokens` are already
        recorded per (provider, model) and already carry their own measured
        corrections -- one of them was re-measured and flipped when a prefix
        grew past a provider's minimum. A list here would be that fact in two
        places, which is the defect this whole module is shaped to avoid.
        """
        caps = None
        try:
            from app.engines.llm.capabilities import capabilities_for

            caps = capabilities_for(provider, model)
        except Exception:  # pragma: no cover - the registry is optional here
            caps = None
        if caps is not None and getattr(caps, "supports_prompt_caching", None) is False:
            return False, provider + "/" + model + " does not cache prompts"
        floor = int(getattr(caps, "min_cacheable_prefix_tokens", 0) or 0) or \
            FALLBACK_MIN_PREFIX_TOKENS
        if prefix_tokens < floor:
            return False, ("prefix is %d tokens, below the %d-token minimum"
                           % (prefix_tokens, floor))
        return True, ""

    # -- the call ----------------------------------------------------------
    def complete(self, handle: PrefixHandle, llm: Any, new_prompt: Any, *,
                 schema: Any = None, budget: Any = None,
                 provider_extra: Optional[dict[str, Any]] = None) -> Any:
        """ONE exit, and it is the model.

        There is deliberately no path that returns a stored response. A prefix
        cache that answered would be a memo table keyed on a prompt, which is
        memory -- the one thing this module may not become. A hit changes the
        REQUEST; it never substitutes for the reply.

        The handle is VERIFIED against the plan the caller brought rather than
        used to rebuild one. The cache holds no blocks, so it cannot rebuild a
        prompt even if some later edit wanted it to; the most it can do is
        disagree, and a disagreement is recorded as a miss.
        """
        stable = list(getattr(new_prompt, "stable", ()) or ())
        live = tuple(_block_id(b) for b in stable)
        hit = (
            bool(handle.key)
            and live == handle.block_ids
            and _schema_version(schema) == handle.schema_version
            and self._now() < handle.expires_at
        )
        extra = dict(provider_extra or {})
        if hit and handle.cacheable:
            extra.update(request_hint(handle.provider))
        res = llm.complete(new_prompt, schema=schema, budget=budget,
                           provider_extra=extra or None)
        try:
            self.store.record(handle.key, hit=hit, usage=getattr(res, "usage", None))
        except Exception:
            logger.warning("prefix cache: could not record usage", exc_info=True)
        return res

    def invalidate(self, handle: PrefixHandle) -> None:
        """Drop the metadata row. It is NOT what makes a stale prefix safe.

        Safety comes from the key: a changed block changes its hash, so a stale
        entry is never named again. This exists for the other reason -- an
        operator clearing what a project accumulated.
        """
        try:
            self.store.delete(getattr(handle, "key", str(handle)))
        except Exception:
            logger.warning("prefix cache: could not invalidate", exc_info=True)

    def stats(self, handle: Optional[PrefixHandle] = None) -> CacheStats:
        row = None
        try:
            row = self.store.get(handle.key) if handle is not None else None
            totals = row if row is not None else self.store.totals()
        except Exception:
            logger.warning("prefix cache: could not read stats", exc_info=True)
            return CacheStats()
        if totals is None:
            return CacheStats()
        saved = int(totals.get("cache_read_tokens", 0) or 0)
        model = (row or {}).get("model") or (handle.model if handle is not None else "")
        return CacheStats(
            calls=int(totals.get("calls", 0) or 0),
            hits=int(totals.get("hits", 0) or 0),
            tokens_saved=saved,
            tokens_written=int(totals.get("cache_write_tokens", 0) or 0),
            input_tokens=int(totals.get("input_tokens", 0) or 0),
            cost_saved_usd=_cost_of(saved, model),
            # MEASURED means the provider reported it. Nothing here is derived
            # from the prefix length, so a provider that reports no cache usage
            # produces zeros and says so rather than a projection.
            measured=saved > 0,
        )


def prefix_key(*, provider: str, model: str, tokenizer: str,
               block_ids: Iterable[str], schema_version: str) -> str:
    """model . tokenizer . provider . prompt version . TOOL SCHEMA VERSION . blocks.

    The block ids carry the system prompt version: the system prompt IS one of
    the stable blocks, so hashing the blocks versions it. The tool schema is
    NOT in the prompt text -- the client attaches it as a native
    structured-output field -- so it needs its own component, or two turns
    whose prompts match but whose schemas differ collide on one key. In this
    harness that is not a theoretical case: reachability, and therefore the
    number of branches `_as_union` emits, is recomputed every turn.
    """
    parts = [provider, model, tokenizer, schema_version, *block_ids]
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def _schema_version(schema: Any) -> str:
    if schema is None:
        return "none"
    try:
        return _sha(json.dumps(schema, sort_keys=True, default=str))
    except Exception:
        return _sha(repr(schema))


def _estimate_tokens(text: str) -> int:
    from app.engines.llm.budget import estimate_tokens

    return estimate_tokens(text)


def _cost_of(tokens: int, model: str) -> Optional[float]:
    """USD the cached tokens would have cost at the full input price.

    `openrouter_catalogue.pricing` is the board this product already reads; an
    unpriced or unknown model returns None, which is a missing number rather
    than a zero pretending to be one.
    """
    if tokens <= 0 or not model:
        return None
    try:
        from app.engines.llm.openrouter_catalogue import pricing

        per_input, _ = pricing(model)
    except Exception:
        return None
    return round(tokens * per_input, 6) if per_input else None


# ---------------------------------------------------------------------------
# Choosing one
# ---------------------------------------------------------------------------
def prefix_cache(*, enabled: Optional[bool] = None,
                 path: Optional[str] = None) -> KVCacheProvider:
    """OFF by default, and unavailable is the same as off.

    Two ways to get `NullPrefixCache`: not switching it on, and switching it on
    somewhere it cannot open a file. Both return an object satisfying the same
    protocol, so no caller has a branch for "no cache" -- which is what makes
    "the run works normally without it" a property rather than a hope.
    """
    if enabled is None:
        enabled = os.environ.get("LABRYNN_KV_CACHE", "0").strip().lower() in {
            "1", "true", "yes", "on"}
    if not enabled:
        return NullPrefixCache()
    try:
        return PrefixCache(PrefixStore(path))
    except Exception:
        logger.warning("prefix cache unavailable; continuing without it", exc_info=True)
        return NullPrefixCache()
