"""The prefix cache is performance state. These tests are why it cannot become
memory.

The user's boundary was: *keep Labrynn's canonical memory in SQLite/run graph,
store only cache metadata, never treat KV cache as evidence.* Agreeing with that
buys nothing -- this codebase's dominant defect is a fact written in two places,
found at least eight times in two days, and a cache that can be read back as
content is that defect industrialised. So each property below is asserted
against the code rather than promised in a docstring.

GATE 2 -- TWO DOMAINS SHARING NO VOCABULARY. A **tram depot** overhead-wire
inspection log and a **seed bank** accession register. Same operations,
disjoint nouns; neither is any benchmark's and neither is on the excluded list.
Every structural property is asserted in both, because passing in one domain and
failing in the other means the code learned a vocabulary rather than an
operation.
"""
import os
import sqlite3
import threading

import pytest

from app.engines.llm.client import CompletionResult, PromptPlan, Section
from app.engines.llm.budget import TokenUsage
from app.engines.llm.kvcache import (
    CacheStats,
    NullPrefixCache,
    PrefixCache,
    PrefixHandle,
    PrefixStore,
    prefix_cache,
    prefix_key,
    request_hint,
)

# --------------------------------------------------------------------------
# Two domains. Both prefixes are deliberately long enough to clear the
# 1,024-token minimum, because a prefix below it is reported uncacheable and
# would test the wrong branch.
# --------------------------------------------------------------------------
TRAM_SENTINEL = "pantograph carbon strip worn to 4.1 mm at substation seven"
SEED_SENTINEL = "accession 'ryegrass-1841' germinated 71 of 100 after vault thaw"

TRAM_BLOCKS = [
    Section("system", "You inspect overhead wire on a tram depot circuit. " * 400),
    Section("evidence", TRAM_SENTINEL + " " * 4 + "contact wire height 5.62 m. " * 200),
]
SEED_BLOCKS = [
    Section("system", "You curate a seed bank vault and its accession register. " * 400),
    Section("evidence", SEED_SENTINEL + " " * 4 + "vault held at minus 18 degrees. " * 200),
]
DOMAINS = pytest.mark.parametrize(
    "blocks,sentinel",
    [(TRAM_BLOCKS, TRAM_SENTINEL), (SEED_BLOCKS, SEED_SENTINEL)],
    ids=["tram-depot", "seed-bank"],
)

WIRE_A = {"type": "object", "properties": {"tool": {"enum": ["a", "b"]}}}
WIRE_B = {"type": "object", "properties": {"tool": {"enum": ["a", "b", "c"]}}}


class CountingLLM:
    """A provider stand-in that counts calls and reports whatever usage it is told.

    It reports NO cache usage by default, which is exactly what a provider
    without prefix caching -- and exactly what the mock model -- reports. A
    saving that appears against this object did not come from a provider.
    """

    def __init__(self, usage: TokenUsage = TokenUsage()) -> None:
        self.calls: list[dict] = []
        self.usage = usage

    def complete(self, prompt, *, schema=None, budget=None, provider_extra=None):
        self.calls.append({"prompt": prompt, "schema": schema, "budget": budget,
                           "provider_extra": provider_extra})
        return CompletionResult(ok=True, source="model", data={"ok": True},
                                provider="test", model="test-1", usage=self.usage)


@pytest.fixture()
def cache(tmp_path):
    c = PrefixCache(PrefixStore(str(tmp_path / "prefixes.db")))
    yield c
    c.store.close()


def _plan(blocks, volatile="what changed since the last inspection?"):
    return PromptPlan(stable=list(blocks), volatile=[volatile])


# ==========================================================================
# 1. NO TEXT ENTERS THE STORE
# ==========================================================================
@DOMAINS
def test_the_store_holds_no_byte_of_what_it_describes(cache, blocks, sentinel):
    """The strongest form available: grep the database FILE for the content.

    Not "no column is named text" and not "we only pass hashes" -- the bytes on
    disk are searched for a sentence that was in the prefix. If a future edit
    ever stores a block "just for debugging", this fails.
    """
    h = cache.prepare_prefix(blocks, provider="openai", model="gpt-4.1", schema=WIRE_A)
    cache.complete(h, CountingLLM(), _plan(blocks), schema=WIRE_A)
    cache.store.close()

    raw = open(cache.store.path, "rb").read()
    for wal in (cache.store.path + "-wal", cache.store.path + "-shm"):
        if os.path.exists(wal):
            raw += open(wal, "rb").read()
    assert sentinel.encode() not in raw
    # And no substantial run of the prefix, not merely the one sentence.
    for block in blocks:
        assert str(block)[:60].encode() not in raw


@DOMAINS
def test_every_stored_value_is_a_hash_a_name_a_count_or_a_time(cache, blocks, sentinel):
    """A column with room for prose is a column something will eventually put
    prose in. This walks every value actually written."""
    h = cache.prepare_prefix(blocks, provider="openai", model="gpt-4.1", schema=WIRE_A)
    cache.complete(h, CountingLLM(), _plan(blocks), schema=WIRE_A)
    conn = sqlite3.connect(cache.store.path)
    row = conn.execute("SELECT * FROM prefixes").fetchone()
    conn.close()
    for value in row:
        if isinstance(value, str):
            # `block_ids` is a JSON list of `label:hash`; the longest legitimate
            # value is a 64-char sha plus a 32-char sanitised label.
            assert len(value) <= 64 + len(blocks) * 64, value[:120]
            assert sentinel[:20] not in value


def test_a_label_carrying_prose_is_sanitised_not_stored(cache):
    """`Section.label` is the one string a caller supplies. It is not trusted.

    The block id keeps at most 32 characters of `[A-Za-z0-9_.:-]`, so a caller
    that smuggles a finding into a label loses the spaces, the punctuation and
    everything past the cut.
    """
    smuggled = "the substation feeder failed at 04:12 and the depot lost traction power"
    h = cache.prepare_prefix([Section(smuggled, "x" * 9000)],
                             provider="openai", model="gpt-4.1")
    stored_label = h.block_ids[0].rsplit(":", 1)[0]
    assert len(stored_label) <= 32
    assert " " not in stored_label
    assert smuggled not in h.block_ids[0]


# ==========================================================================
# 2. THE CACHE NEVER ANSWERS
# ==========================================================================
@DOMAINS
def test_a_hit_still_calls_the_model_every_single_time(cache, blocks, sentinel):
    """The invariant that keeps this a cache and not a memo table.

    Ten identical calls on one handle: ten provider calls. A prefix cache that
    ever returned a stored response would be keyed memory, which is the thing
    the user's boundary forbids -- and it is forbidden here by there being no
    branch in `complete` that returns without calling.
    """
    llm = CountingLLM()
    h = cache.prepare_prefix(blocks, provider="openai", model="gpt-4.1", schema=WIRE_A)
    results = [cache.complete(h, llm, _plan(blocks), schema=WIRE_A) for _ in range(10)]
    assert len(llm.calls) == 10
    assert cache.stats(h).hits == 10          # every one a hit
    assert cache.stats(h).calls == 10         # and every one still a call
    # The object handed back is the provider's own, not a copy or a replay.
    assert all(r.source == "model" and r.provider == "test" for r in results)


@DOMAINS
def test_the_cache_cannot_rebuild_a_prompt_it_can_only_disagree(cache, blocks, sentinel):
    """The handle never holds the blocks, so a changed prefix is a MISS -- the
    cache has nothing to substitute and nothing to repair with."""
    llm = CountingLLM()
    h = cache.prepare_prefix(blocks, provider="openai", model="gpt-4.1", schema=WIRE_A)
    changed = [blocks[0], Section("evidence", "the reading was revised")]
    cache.complete(h, llm, _plan(changed), schema=WIRE_A)
    assert cache.stats(h).hits == 0
    assert len(llm.calls) == 1                 # still sent, still answered
    # And what went to the model is the caller's plan, untouched.
    assert llm.calls[0]["prompt"].stable == changed


# ==========================================================================
# 3. THE KEY -- and the part specific to this harness
# ==========================================================================
@DOMAINS
def test_the_tool_schema_version_is_part_of_the_key(cache, blocks, sentinel):
    """Measured: in this harness the wire schema changes WITHIN a run.

    `_as_union` emits one branch per REACHABLE tool and reachability is
    recomputed every turn, so two turns can carry identical prompt TEXT and
    different schemas. The schema is attached as a native structured-output
    field, not as prompt text, so hashing the blocks alone would give both
    turns one key and serve turn 1's prefix as a hit on turn 2.
    """
    a = cache.prepare_prefix(blocks, provider="openai", model="gpt-4.1", schema=WIRE_A)
    b = cache.prepare_prefix(blocks, provider="openai", model="gpt-4.1", schema=WIRE_B)
    assert a.block_ids == b.block_ids          # the prompt text is identical
    assert a.key != b.key                      # the key is not

    llm = CountingLLM()
    cache.complete(a, llm, _plan(blocks), schema=WIRE_B)
    assert cache.stats(a).hits == 0            # and the mismatch is a miss


@DOMAINS
def test_a_changed_evidence_block_is_a_new_key_without_anyone_invalidating(
        cache, blocks, sentinel):
    """Invalidation on changed evidence is a CONSEQUENCE of the key, not a chore.

    Nothing calls `invalidate` here. The revised block hashes differently, so
    the stale entry is simply never named again.
    """
    before = cache.prepare_prefix(blocks, provider="openai", model="gpt-4.1", schema=WIRE_A)
    revised = [blocks[0], Section("evidence", str(blocks[1]) + " superseded 12 June")]
    after = cache.prepare_prefix(revised, provider="openai", model="gpt-4.1", schema=WIRE_A)
    assert before.key != after.key
    assert before.prefix_hash != after.prefix_hash


def test_the_key_separates_provider_model_and_tokenizer():
    base = dict(block_ids=("system:aaaa",), schema_version="s1")
    k = prefix_key(provider="openai", model="gpt-4.1", tokenizer="t", **base)
    assert k != prefix_key(provider="google", model="gpt-4.1", tokenizer="t", **base)
    assert k != prefix_key(provider="openai", model="gpt-4o", tokenizer="t", **base)
    assert k != prefix_key(provider="openai", model="gpt-4.1", tokenizer="t2", **base)


def test_invalidate_drops_the_row_and_nothing_else(cache):
    h = cache.prepare_prefix([Section("system", "y" * 9000)],
                             provider="openai", model="gpt-4.1")
    assert cache.store.get(h.key) is not None
    cache.invalidate(h)
    assert cache.store.get(h.key) is None


# ==========================================================================
# 4. THE THREAD BOUNDARY -- the trap that cost `_RUN_QUARANTINE` its whole life
# ==========================================================================
@DOMAINS
def test_a_handle_survives_the_thread_the_provider_call_runs_in(cache, blocks, sentinel):
    """`client._call_with_result_timeout` runs every provider call in a
    `threading.Thread`, and a thread starts in a FRESH context -- which is how
    `_RUN_QUARANTINE`, a `ContextVar`, recorded nothing for its entire life
    while every run reported that it had routed around nothing.

    So this is verified by EXECUTION across the boundary rather than by reading:
    the handle is prepared on the main thread and `complete` is called inside a
    worker. It holds because a handle is a plain frozen value, not ambient
    state -- there is no `ContextVar` and no thread-local in the module.
    """
    llm = CountingLLM()
    h = cache.prepare_prefix(blocks, provider="openai", model="gpt-4.1", schema=WIRE_A)
    seen: dict = {}

    def worker():
        cache.complete(h, llm, _plan(blocks), schema=WIRE_A)
        seen["stats"] = cache.stats(h)

    t = threading.Thread(target=worker)
    t.start()
    t.join(10)
    assert not t.is_alive()
    assert len(llm.calls) == 1
    assert seen["stats"].hits == 1                   # the worker saw the hit
    assert cache.stats(h).hits == 1                  # and so does the main thread


def test_two_concurrent_runs_do_not_narrow_or_wipe_each_other(tmp_path):
    """Handles are values, so two runs sharing one store cannot bleed into each
    other's routing the way the process-wide quarantine set did.

    THIS TEST FOUND A REAL BUG ON ITS FIRST RUN. `PrefixStore` originally held
    ONE `sqlite3.connect(..., check_same_thread=False)` for its lifetime, and
    two threads writing it raised `InterfaceError: bad parameter or other API
    misuse` -- `check_same_thread=False` permits cross-thread use, it does not
    make one connection safe for simultaneous use. Every provider call in this
    codebase runs in its own thread, so the shared connection would have failed
    in production and only there. Four threads and twenty-five rounds each,
    because two and five is thin cover for a race.
    """
    cache = PrefixCache(PrefixStore(str(tmp_path / "p.db")))
    a = cache.prepare_prefix(TRAM_BLOCKS, provider="openai", model="gpt-4.1", schema=WIRE_A)
    b = cache.prepare_prefix(SEED_BLOCKS, provider="openai", model="gpt-4.1", schema=WIRE_A)
    llm = CountingLLM()
    errs: list = []
    ROUNDS = 25

    def run(handle, blocks):
        try:
            for _ in range(ROUNDS):
                cache.complete(handle, llm, _plan(blocks), schema=WIRE_A)
        except Exception as e:  # pragma: no cover - a failure here is the finding
            errs.append(e)

    ts = [threading.Thread(target=run, args=(a, TRAM_BLOCKS)),
          threading.Thread(target=run, args=(b, SEED_BLOCKS)),
          threading.Thread(target=run, args=(a, TRAM_BLOCKS)),
          threading.Thread(target=run, args=(b, SEED_BLOCKS))]
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    assert not errs, errs[:3]
    assert cache.stats(a).hits == 2 * ROUNDS
    assert cache.stats(b).hits == 2 * ROUNDS
    cache.store.close()


# ==========================================================================
# 5. THE RUN IS UNAFFECTED WHEN THE CACHE IS ABSENT
# ==========================================================================
@DOMAINS
def test_without_a_cache_the_call_is_byte_identical(blocks, sentinel):
    """Proven, not asserted: the same plan is sent through `NullPrefixCache` and
    then called directly, and the two requests are compared field by field."""
    plan = _plan(blocks)
    direct = CountingLLM()
    direct.complete(plan, schema=WIRE_A, budget=None, provider_extra=None)

    through = CountingLLM()
    null = NullPrefixCache()
    h = null.prepare_prefix(blocks, provider="openai", model="gpt-4.1", schema=WIRE_A)
    null.complete(h, through, plan, schema=WIRE_A, budget=None, provider_extra=None)

    assert len(direct.calls) == len(through.calls) == 1
    d, t = direct.calls[0], through.calls[0]
    assert d["prompt"].full_text() == t["prompt"].full_text()
    assert d["schema"] == t["schema"]
    assert d["provider_extra"] == t["provider_extra"] is None
    assert null.stats(h) == CacheStats()


def test_a_cache_that_cannot_open_its_file_degrades_to_no_cache(tmp_path):
    """Switched ON but unusable must be indistinguishable from switched off.

    The directory path is occupied by a FILE, so opening the database beneath it
    cannot succeed; the factory returns the null provider and the model is still
    called.
    """
    blocked = tmp_path / "not-a-directory"
    blocked.write_text("this path is a file", encoding="utf-8")
    c = prefix_cache(enabled=True, path=str(blocked / "sub" / "prefixes.db"))
    assert isinstance(c, NullPrefixCache)
    llm = CountingLLM()
    h = c.prepare_prefix(TRAM_BLOCKS, provider="openai", model="gpt-4.1")
    c.complete(h, llm, _plan(TRAM_BLOCKS), schema=WIRE_A)
    assert len(llm.calls) == 1


def test_it_is_off_unless_someone_turns_it_on(monkeypatch):
    monkeypatch.delenv("LABRYNN_KV_CACHE", raising=False)
    assert isinstance(prefix_cache(), NullPrefixCache)
    monkeypatch.setenv("LABRYNN_KV_CACHE", "0")
    assert isinstance(prefix_cache(), NullPrefixCache)


def test_the_user_chooses_where_the_cache_lives(tmp_path, monkeypatch):
    """Local-first. `LABRYNN_KV_CACHE_DIR` wins over the default, and the
    default is `state_root()` -- which moved out of the repository today, so a
    hardcoded in-repo path here would be the bug that destroyed a corpus."""
    from app.engines.llm import kvcache

    monkeypatch.setenv("LABRYNN_KV_CACHE_DIR", str(tmp_path / "somewhere-else"))
    assert kvcache.default_cache_dir() == tmp_path / "somewhere-else"
    monkeypatch.delenv("LABRYNN_KV_CACHE_DIR", raising=False)
    from app.config import state_root

    assert kvcache.default_cache_dir() == state_root() / "kv_cache"


# ==========================================================================
# 6. THE NUMBER IS THE PROVIDER'S, NEVER A PROJECTION
# ==========================================================================
@DOMAINS
def test_a_provider_that_reports_no_cache_yields_no_saving(cache, blocks, sentinel):
    """A ~4,000-token prefix sent ten times and reported as uncached saves zero.

    This is the tripwire this project needs most. `get_llm()` does not raise
    when no key is configured -- it logs USING MOCK LLM and answers with canned
    text -- so a cache test that "works" may be caching a mock. A mock reports
    no usage, and `tokens_saved` is read from provider usage and nowhere else,
    so a mock can only ever produce zeros and `measured=False`.
    """
    llm = CountingLLM(TokenUsage(input_tokens=9000, output_tokens=40, calls=1, measured=True))
    h = cache.prepare_prefix(blocks, provider="openai", model="gpt-4.1", schema=WIRE_A)
    for _ in range(10):
        cache.complete(h, llm, _plan(blocks), schema=WIRE_A)
    s = cache.stats(h)
    assert h.prefix_tokens > 1000                # there WAS a big prefix
    assert s.hits == 10                          # and every call matched it
    assert s.tokens_saved == 0                   # and the saving is still zero
    assert s.hit_rate == 0.0
    assert s.measured is False
    assert s.cost_saved_usd is None


@DOMAINS
def test_a_saving_is_the_providers_own_reported_number(cache, blocks, sentinel):
    llm = CountingLLM(TokenUsage(input_tokens=7858, cache_read_tokens=4603,
                                 calls=1, measured=True))
    h = cache.prepare_prefix(blocks, provider="openai", model="gpt-4.1", schema=WIRE_A)
    cache.complete(h, llm, _plan(blocks), schema=WIRE_A)
    s = cache.stats(h)
    assert s.tokens_saved == 4603
    assert round(s.hit_rate, 4) == round(4603 / 7858, 4)
    assert s.measured is True


def test_stats_on_an_unknown_handle_are_zero_not_an_error(cache):
    ghost = PrefixHandle(key="nothing-was-ever-written-here", provider="openai",
                         model="gpt-4.1", tokenizer="t", schema_version="s",
                         prefix_tokens=0, block_ids=(), expires_at=0.0)
    assert cache.stats(ghost) == CacheStats()


# ==========================================================================
# 7. WHAT REACHES THE WIRE
# ==========================================================================
def test_nothing_is_added_to_a_request_for_a_provider_that_caches_implicitly():
    """The empty hint is the CORRECT answer for most providers, not a gap.

    OpenAI, Google and the OpenAI-compatible aggregators cache a repeated prefix
    without being asked, and `PromptPlan` already puts the stable half first.
    A hint invented for them would be an unportable key on every call buying
    nothing.
    """
    for provider in ("openai", "google", "openrouter", "anthropic", "groq", ""):
        assert request_hint(provider) == {}


def test_a_local_server_is_told_to_reuse_the_prefix(tmp_path):
    """`custom` is how an operator-supplied `LLM_BASE_URL` -- a local llama.cpp
    or vLLM -- is named, and that is the one case where prefix reuse must be
    REQUESTED rather than inferred."""
    cache = PrefixCache(PrefixStore(str(tmp_path / "p.db")))
    llm = CountingLLM()
    h = cache.prepare_prefix(TRAM_BLOCKS, provider="custom", model="local-1", schema=WIRE_A)
    cache.complete(h, llm, _plan(TRAM_BLOCKS), schema=WIRE_A)
    assert llm.calls[0]["provider_extra"] == {"cache_prompt": True}
    # A MISS sends nothing extra: the hint says "you have seen this prefix",
    # and on a miss that would be false.
    cache.complete(h, llm, _plan([Section("system", "different")]), schema=WIRE_A)
    assert llm.calls[1]["provider_extra"] is None
    cache.store.close()


def test_a_prefix_below_the_providers_minimum_is_reported_uncacheable(tmp_path):
    cache = PrefixCache(PrefixStore(str(tmp_path / "p.db")))
    h = cache.prepare_prefix([Section("system", "short")],
                             provider="custom", model="local-1")
    assert h.cacheable is False
    assert "minimum" in h.reason
    llm = CountingLLM()
    cache.complete(h, llm, _plan([Section("system", "short")]))
    assert llm.calls[0]["provider_extra"] is None   # and no hint goes out
    cache.store.close()


def test_the_capability_registry_is_the_only_opinion_about_caching(tmp_path):
    """No second table of who caches. `supports_prompt_caching` already exists
    per (provider, model) and already carries its own measured corrections."""
    import app.engines.llm.kvcache as kvcache

    cache = PrefixCache(PrefixStore(str(tmp_path / "p.db")))

    class Caps:
        supports_prompt_caching = False
        min_cacheable_prefix_tokens = 1024

    import app.engines.llm.capabilities as caps_mod
    original = caps_mod.capabilities_for
    caps_mod.capabilities_for = lambda p, m: Caps()
    try:
        h = cache.prepare_prefix(TRAM_BLOCKS, provider="openai", model="gpt-4.1")
    finally:
        caps_mod.capabilities_for = original
    assert h.cacheable is False
    assert "does not cache prompts" in h.reason
    assert kvcache.FALLBACK_MIN_PREFIX_TOKENS == 1024
    cache.store.close()


# ==========================================================================
# 8. AND THE WINDOW IT DOES NOT RETURN
# ==========================================================================
@DOMAINS
def test_a_cached_prefix_still_occupies_the_whole_window(cache, blocks, sentinel):
    """The context ceiling is physical. A prefix cache returns cost and latency
    and not one token of window, so `demote_finished_reads` is complementary
    and not superseded -- the prompt that goes out on a hit is the same length
    as the prompt that goes out on a miss.
    """
    llm = CountingLLM()
    plan = _plan(blocks)
    h = cache.prepare_prefix(blocks, provider="openai", model="gpt-4.1", schema=WIRE_A)
    cache.complete(h, llm, plan, schema=WIRE_A)          # miss -> hit is the same plan
    cache.complete(h, llm, plan, schema=WIRE_A)
    sent = [len(c["prompt"].full_text()) for c in llm.calls]
    assert sent[0] == sent[1] == len(plan.full_text())
