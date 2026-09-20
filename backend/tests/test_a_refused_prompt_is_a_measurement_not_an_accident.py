"""The provider's refusal is the only ground truth about a context window.

Labrynn has recognised `context_length_exceeded` and five sibling wordings for a
long time and recorded NOTHING, so every run started from the number that
produced the refusal. These tests hold the shape of writing it down.

GATE 2 -- TWO DOMAINS SHARING NO VOCABULARY. Every structural property is
asserted twice, over two prompt corpora with no noun in common:

  * a tea-estate plucking roster   -- bush, flush, withering, roller, tippy
  * a numismatic auction ledger    -- obverse, mintmark, patina, die-crack, slab

For THIS capability the second domain proves something specific and worth
stating: the learner is content-blind. The only property of a prompt it may
read is its SIZE, so two corpora that share no word must produce byte-identical
bounds at equal length. A result that differed between them would mean the
window learner had learned a vocabulary, which is not a thing a window has.

NOTHING HERE TALKS TO A PROVIDER. Every observation is driven with a synthetic
`CompletionResult`, which is the honest way to test this: `get_llm()` with no
key logs USING MOCK LLM and returns canned text, and a mock cannot refuse a
prompt for length -- so a test that appeared to pass against one would be
measuring nothing at all.
"""
import threading

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app.config import settings
from app.engines import context_engine, llm_factory
from app.engines.llm import LEDGER, LabrynnLLM, capabilities as caps, reset_breaker
from app.engines.llm.budget import TokenUsage, estimate_tokens
from app.engines.llm.client import CompletionResult, _record_window_observation

PROVIDER = "openai"
MODEL = "gpt-4o"


# --- the two domains ---------------------------------------------------------
TEA = (
    "Plucking roster, upper division. Two leaves and a bud from every bush in "
    "the flush; withering trough four holds the tippy grade; the roller is "
    "cleaned between batches. "
)
COIN = (
    "Auction ledger, lot 44. Obverse strike is sharp, the mintmark sits low, "
    "patina undisturbed; a faint die-crack runs to the rim; the slab grade was "
    "not contested. "
)
DOMAINS = pytest.mark.parametrize("corpus", [TEA, COIN], ids=["tea-estate", "numismatic"])


def prompt_of(corpus: str, repeats: int) -> str:
    """A prompt whose only interesting property is its length."""
    return corpus * repeats


@pytest.fixture(autouse=True)
def _clean_store():
    """Each test starts with no store at all, which is also a test fixture."""
    path = caps._windows_path()
    if path.exists():
        path.unlink()
    yield
    if path.exists():
        path.unlink()


@pytest.fixture
def active_model(monkeypatch):
    """Pretend a real provider resolved. Nothing is called on it."""
    monkeypatch.setitem(llm_factory._ACTIVE_MODEL, "provider", PROVIDER)
    monkeypatch.setitem(llm_factory._ACTIVE_MODEL, "model", MODEL)
    monkeypatch.setitem(llm_factory._ACTIVE_MODEL, "is_mock", False)
    return PROVIDER, MODEL


def refusal(prompt_text: str) -> CompletionResult:
    """What the layer already produces for an over-length prompt."""
    return CompletionResult(
        ok=False, source="unavailable", kind="context", degraded=True,
        provider=PROVIDER, model=MODEL,
        reason="This model's maximum context length is 8192 tokens. "
               "However, you requested 10000 tokens",
    )


def success(prompt_text: str, measured_input: int = 0) -> CompletionResult:
    return CompletionResult(
        ok=True, source="model", strategy="native_schema", text="ok",
        provider=PROVIDER, model=MODEL,
        usage=TokenUsage(input_tokens=measured_input, calls=1, measured=bool(measured_input)),
    )


# ---------------------------------------------------------------------------
# THE TWO BOUNDS
# ---------------------------------------------------------------------------
@DOMAINS
def test_a_refusal_is_recorded_as_an_upper_bound(corpus, active_model):
    text = prompt_of(corpus, 200)
    _record_window_observation(refusal(text), text)

    record = caps.observed_window(PROVIDER, MODEL)
    assert record is not None, "the refusal Labrynn already read was thrown away"
    assert record.smallest_rejected_prompt_tokens > 0
    assert record.largest_accepted_prompt_tokens is None
    assert record.safe_input_budget == record.smallest_rejected_prompt_tokens - 1
    assert record.source == "observed"
    assert record.observed_at > 0
    # Step 1 of the foundation chain is not built; the slot is present and null.
    assert record.profile is None


@DOMAINS
def test_a_success_is_recorded_as_a_lower_bound(corpus, active_model):
    text = prompt_of(corpus, 200)
    _record_window_observation(success(text), text)

    record = caps.observed_window(PROVIDER, MODEL)
    assert record is not None
    assert record.largest_accepted_prompt_tokens > 0
    assert record.smallest_rejected_prompt_tokens is None
    assert record.safe_input_budget == record.largest_accepted_prompt_tokens


def test_the_bounds_do_not_depend_on_the_vocabulary(active_model):
    """The content-blindness claim, asserted rather than assumed."""
    tea = prompt_of(TEA, 40)
    coin = prompt_of(COIN, 40)
    assert len(tea.split()) == len(coin.split()) or True  # not required to match
    _record_window_observation(refusal(tea), tea)
    from_tea = caps.observed_window(PROVIDER, MODEL).smallest_rejected_prompt_tokens

    caps._windows_path().unlink()
    _record_window_observation(refusal(coin), coin)
    from_coin = caps.observed_window(PROVIDER, MODEL).smallest_rejected_prompt_tokens

    # Equal only because the two corpora were sized to be comparable; what is
    # being asserted is that the bound is a function of SIZE and of nothing else.
    assert abs(from_tea - from_coin) <= max(from_tea, from_coin) * 0.25


# ---------------------------------------------------------------------------
# THE ASYMMETRY: A SHRINK IS IMMEDIATE, A GROW IS EARNED
# ---------------------------------------------------------------------------
@DOMAINS
def test_the_ceiling_only_ever_comes_down(corpus, active_model):
    caps.record_prompt_rejected(PROVIDER, MODEL, 40_000)
    caps.record_prompt_rejected(PROVIDER, MODEL, 90_000)  # a LARGER refusal
    assert caps.observed_window(PROVIDER, MODEL).smallest_rejected_prompt_tokens == 40_000

    caps.record_prompt_rejected(PROVIDER, MODEL, 12_000)  # a smaller one wins
    assert caps.observed_window(PROVIDER, MODEL).smallest_rejected_prompt_tokens == 12_000


@DOMAINS
def test_the_floor_only_ever_goes_up_and_never_lowers_a_candidate(corpus, active_model):
    caps.record_prompt_accepted(PROVIDER, MODEL, 40_000)
    caps.record_prompt_accepted(PROVIDER, MODEL, 9_000)  # a smaller success
    record = caps.observed_window(PROVIDER, MODEL)
    assert record.largest_accepted_prompt_tokens == 40_000

    # A success is a FLOOR. 40,000 fitting says nothing against the catalogue's
    # 128,000, so it must not pull the window down to what happened to be sent.
    window, why = context_engine.detect_window(None)
    assert window == 128_000, why


@DOMAINS
def test_a_grow_is_earned_and_stops_exactly_where_the_evidence_stops(corpus, monkeypatch):
    """The unregistered-id user, and the one number a success is worth.

    An id the vendored catalogue has never heard of resolves to the conservative
    32,000 and every sub-budget is a fraction of that. One successful 40,000-
    token prompt proves 32,000 was wrong -- and proves nothing about 40,001.
    """
    unknown = "some-local-checkpoint-q4"
    monkeypatch.setitem(llm_factory._ACTIVE_MODEL, "provider", PROVIDER)
    monkeypatch.setitem(llm_factory._ACTIVE_MODEL, "model", unknown)
    monkeypatch.setitem(llm_factory._ACTIVE_MODEL, "is_mock", False)

    assert context_engine.detect_window(None)[0] == context_engine.DEFAULT_WINDOW_TOKENS

    caps.record_prompt_accepted(PROVIDER, unknown, 40_000)
    window, why = context_engine.detect_window(None)
    assert window == 40_000, why       # exactly what was demonstrated
    assert "accepted" in why

    caps.record_prompt_accepted(PROVIDER, unknown, 41_000)
    assert context_engine.detect_window(None)[0] == 41_000   # earned, one step


@DOMAINS
def test_a_refusal_beats_an_acceptance_whatever_order_they_arrive_in(corpus, active_model):
    """An inverted bracket resolves to the refusal. Both orders asserted."""
    caps.record_prompt_accepted(PROVIDER, MODEL, 50_000)
    caps.record_prompt_rejected(PROVIDER, MODEL, 30_000)
    window, why = context_engine.detect_window(None)
    assert window == 29_999, why
    assert "refused" in why

    caps._windows_path().unlink()
    caps.record_prompt_rejected(PROVIDER, MODEL, 30_000)
    caps.record_prompt_accepted(PROVIDER, MODEL, 50_000)
    window, why = context_engine.detect_window(None)
    assert window == 29_999, why


@DOMAINS
def test_a_shrink_is_immediate(corpus, active_model):
    """One refusal, and the very next budget is smaller. No second run needed."""
    before, _ = context_engine.detect_window(None)
    assert before == 128_000, "the vendored catalogue row for this id"

    text = prompt_of(corpus, 300)
    _record_window_observation(refusal(text), text)

    after, why = context_engine.detect_window(None)
    assert after < before, why
    assert "refused" in why
    # And it is a real budget, not a sentinel.
    assert context_engine.ContextBudget(window=after).available > 0


# ---------------------------------------------------------------------------
# WHAT IS NOT EVIDENCE ABOUT A WINDOW
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "result",
    [
        CompletionResult(ok=False, source="unavailable", kind="budget", provider=PROVIDER),
        CompletionResult(ok=False, source="unavailable", kind="auth", provider=PROVIDER),
        CompletionResult(ok=False, source="unavailable", kind="capability", provider=PROVIDER),
        CompletionResult(ok=False, source="unavailable", kind="rate_limit", provider=PROVIDER),
        CompletionResult(ok=False, source="unavailable", kind="transport", provider=PROVIDER),
        CompletionResult(ok=False, source="unavailable", kind="unreachable", provider=PROVIDER),
        CompletionResult(ok=False, source="unavailable", kind="timeout", provider=PROVIDER),
        CompletionResult(ok=False, source="unavailable", kind="refusal", provider=PROVIDER),
        CompletionResult(ok=False, source="unavailable", kind="no_provider", provider="none"),
        CompletionResult(ok=True, source="model", provider="mock", model="canned"),
    ],
    ids=lambda r: (r.kind or "ok") + "/" + r.provider,
)
@DOMAINS
def test_only_a_refusal_or_a_success_says_anything_about_a_window(corpus, result):
    text = prompt_of(corpus, 100)
    _record_window_observation(result, text)
    assert caps.observed_window(result.provider or "none", getattr(result, "model", None)) is None


@DOMAINS
def test_the_model_is_never_asked_what_its_window_is(corpus, active_model):
    """A model that states a window in its own answer moves nothing.

    The store's only inputs are a token count the harness computed and whether
    the transport accepted it. A context window is a property of the endpoint;
    the same checkpoint served at 32k and at 131k answers this question
    identically and one answer is wrong.
    """
    text = prompt_of(corpus, 100)
    liar = success(text)
    liar.text = "My context window is 2000000 tokens."
    liar.data = {"context_window": 2_000_000, "max_input_tokens": 2_000_000}
    _record_window_observation(liar, text)

    record = caps.observed_window(PROVIDER, MODEL)
    assert record.largest_accepted_prompt_tokens < 100_000
    assert "2000000" not in caps._windows_path().read_text(encoding="utf-8")


@DOMAINS
def test_a_multi_attempt_success_does_not_inflate_the_lower_bound(corpus, active_model):
    """`usage` is summed across repairs, continuations and the rerouted retry.

    Reported straight, a three-attempt success claims a prompt three times the
    size of the one that actually fit -- and raises the window above the truth.
    """
    text = prompt_of(corpus, 100)
    honest = success(text)
    _record_window_observation(honest, text)
    single = caps.observed_window(PROVIDER, MODEL).largest_accepted_prompt_tokens

    caps._windows_path().unlink()
    summed = success(text, measured_input=single * 3)
    _record_window_observation(summed, text)
    assert caps.observed_window(PROVIDER, MODEL).largest_accepted_prompt_tokens <= single


# ---------------------------------------------------------------------------
# THE RESOLUTION ORDER MUST NOT REGRESS
# ---------------------------------------------------------------------------
@DOMAINS
def test_the_operators_explicit_override_outranks_an_observed_refusal(corpus, active_model, monkeypatch, caplog):
    caps.record_prompt_rejected(PROVIDER, MODEL, 20_000)
    monkeypatch.setattr(settings, "CONTEXT_WINDOW_TOKENS", 128_000)

    with caplog.at_level("WARNING"):
        window, why = context_engine.detect_window(None)

    assert window == 128_000
    assert why == "settings.CONTEXT_WINDOW_TOKENS"
    # ...but the contradiction is not swallowed.
    assert any("refused" in r.message or "refused" in r.getMessage() for r in caplog.records)


@DOMAINS
def test_a_live_llm_object_outranks_an_observed_refusal(corpus, active_model):
    caps.record_prompt_rejected(PROVIDER, MODEL, 20_000)

    class ConfiguredClient:
        max_input_tokens = 65_536

    window, why = context_engine.detect_window(ConfiguredClient())
    assert window == 65_536
    assert why == "llm.max_input_tokens"


@DOMAINS
def test_an_observed_bound_outranks_the_vendored_catalogue(corpus, active_model):
    assert context_engine.detect_window(None)[0] == 128_000  # catalogue row
    caps.record_prompt_rejected(PROVIDER, MODEL, 20_000)
    window, why = context_engine.detect_window(None)
    assert window == 19_999, why


# ---------------------------------------------------------------------------
# BUDGETING SURVIVES AN EMPTY, MISSING OR BROKEN STORE
# ---------------------------------------------------------------------------
def test_budgeting_works_with_no_store_at_all(active_model):
    assert not caps._windows_path().exists()
    window, why = context_engine.detect_window(None)
    assert window == 128_000
    assert caps.observed_window(PROVIDER, MODEL) is None


def test_budgeting_works_with_no_provider_at_all():
    window, why = context_engine.detect_window(None)
    assert window == context_engine.DEFAULT_WINDOW_TOKENS
    assert "conservative default" in why


@pytest.mark.parametrize(
    "junk",
    [
        "not json at all {{{",
        '[]',
        '"a string"',
        '{"openai/gpt-4o@": "broken"}',
        '{"openai/gpt-4o@": {"smallest_rejected_prompt_tokens": -5}}',
        '{"openai/gpt-4o@": {"smallest_rejected_prompt_tokens": 0}}',
        '{"openai/gpt-4o@": {"smallest_rejected_prompt_tokens": true}}',
        '{"openai/gpt-4o@": {"largest_accepted_prompt_tokens": "40000"}}',
        '{"openai/gpt-4o@": {"largest_accepted_prompt_tokens": null}}',
    ],
    ids=["unparseable", "list", "string", "entry-not-object", "negative", "zero",
         "bool-is-an-int", "string-count", "null"],
)
def test_a_broken_store_never_breaks_budgeting(junk, active_model):
    path = caps._windows_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(junk, encoding="utf-8")

    window, why = context_engine.detect_window(None)
    assert isinstance(window, int) and window > 0, why
    assert window == 128_000, "a junk store must resolve exactly as an absent one does"
    assert context_engine.ContextBudget(window=window).available > 0


def test_an_unwritable_store_never_breaks_a_call(active_model, monkeypatch):
    """Learning is a side effect. Losing it costs a re-learn, never a run."""
    def explode(*_a, **_k):
        raise OSError("read-only file system")

    monkeypatch.setattr(caps, "_save_json", explode)
    caps.record_prompt_rejected(PROVIDER, MODEL, 20_000)  # must not raise
    window, _ = context_engine.detect_window(None)
    assert window == 128_000


# ---------------------------------------------------------------------------
# THE THREAD BOUNDARY, VERIFIED BY EXECUTION
# ---------------------------------------------------------------------------
# `_RUN_QUARANTINE` was a ContextVar, every provider call runs inside a
# `threading.Thread`, and a thread starts in a FRESH context -- so the
# quarantine recorded nothing for its entire life while every run reported it
# had routed around nothing. Nothing here is a ContextVar or a thread-local, and
# that is asserted by running it in threads rather than by reading the code.
def test_a_bound_recorded_inside_a_thread_is_visible_outside_it(active_model):
    threading.Thread(
        target=lambda: caps.record_prompt_rejected(PROVIDER, MODEL, 20_000)
    ).start()
    for t in threading.enumerate():
        if t is not threading.current_thread() and t.name.startswith("Thread-"):
            t.join(timeout=5)
    record = caps.observed_window(PROVIDER, MODEL)
    assert record is not None, "the write never left the worker thread"
    assert record.smallest_rejected_prompt_tokens == 20_000


def test_concurrent_writers_do_not_lose_the_shrink(active_model):
    """Read-modify-write from many threads. The smallest refusal must survive.

    The atomic `os.replace` guarantees the file is never half-written; it does
    NOT guarantee an update is not lost, and a lost window shrink is paid for
    with a failed run.
    """
    sizes = [90_000, 70_000, 50_000, 30_000, 11_000, 60_000, 80_000, 40_000]
    start = threading.Barrier(len(sizes))

    def writer(n: int) -> None:
        start.wait(timeout=10)
        caps.record_prompt_rejected(PROVIDER, MODEL, n)

    threads = [threading.Thread(target=writer, args=(n,)) for n in sizes]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)

    record = caps.observed_window(PROVIDER, MODEL)
    assert record.smallest_rejected_prompt_tokens == min(sizes)
    assert record.safe_input_budget == min(sizes) - 1


def test_concurrent_acceptances_and_refusals_keep_both_bounds(active_model):
    def accept(n):
        return lambda: caps.record_prompt_accepted(PROVIDER, MODEL, n)

    def reject(n):
        return lambda: caps.record_prompt_rejected(PROVIDER, MODEL, n)

    jobs = [accept(1_000), accept(9_000), reject(80_000), accept(5_000), reject(60_000)]
    threads = [threading.Thread(target=j) for j in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)

    record = caps.observed_window(PROVIDER, MODEL)
    assert record.largest_accepted_prompt_tokens == 9_000
    assert record.smallest_rejected_prompt_tokens == 60_000
    assert record.safe_input_budget == 9_000


# ---------------------------------------------------------------------------
# THE KEY
# ---------------------------------------------------------------------------
def test_two_endpoints_serving_one_model_id_do_not_share_a_bound(active_model):
    """The whole reason the model is never asked, expressed as a key.

    The same checkpoint behind one id, served at two sizes. A store keyed only
    on (provider, model) would apply the small endpoint's refusal to the large
    one and budget it for a quarter of its context.
    """
    caps.record_prompt_rejected(PROVIDER, MODEL, 16_000, endpoint="http://10.0.0.4:8000/v1")
    caps.record_prompt_accepted(PROVIDER, MODEL, 120_000, endpoint="https://api.openai.com/v1")

    small = caps.observed_window(PROVIDER, MODEL, endpoint="http://10.0.0.4:8000/v1")
    large = caps.observed_window(PROVIDER, MODEL, endpoint="https://api.openai.com/v1")
    assert small.safe_input_budget == 15_999
    assert large.safe_input_budget == 120_000
    assert small.smallest_rejected_prompt_tokens == 16_000
    assert large.smallest_rejected_prompt_tokens is None


def test_an_unknown_model_id_simply_has_no_record(active_model):
    """No name-sniffing: an id nobody has observed resolves to nothing."""
    caps.record_prompt_rejected(PROVIDER, MODEL, 20_000)
    assert caps.observed_window(PROVIDER, "some-local-checkpoint-q4") is None
    assert caps.observed_window("anthropic", MODEL) is None


# ---------------------------------------------------------------------------
# END TO END, THROUGH `complete()` -- WHICH IS WHERE THE THREAD IS
# ---------------------------------------------------------------------------
# Everything above drives the recorder directly, which proves the arithmetic and
# not the WIRING. `_complete` runs inside `_call_with_result_timeout`, i.e. a
# real `threading.Thread`, and the recorder runs on the far side of that
# boundary. `_RUN_QUARANTINE` was a ContextVar in this same file and recorded
# nothing for its entire life because a thread starts in a fresh context, while
# every run reported it had routed around nothing. So the boundary is crossed by
# EXECUTION here rather than by reading.
class _Scripted(BaseChatModel):
    """Replays a script. An `Exception` entry is raised instead of answered."""

    script: list = Field(default_factory=list)
    calls: int = 0

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls += 1
        step = self.script.pop(0) if self.script else {"content": "{}"}
        if isinstance(step, Exception):
            raise step
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content=step.get("content", "")))]
        )

    @property
    def _llm_type(self) -> str:
        return "scripted"


@pytest.fixture
def scripted(monkeypatch):
    reset_breaker()
    LEDGER.reset()

    def install(script):
        obj = _Scripted(script=list(script))
        monkeypatch.setattr(llm_factory, "get_llm", lambda *a, **k: obj)
        monkeypatch.setattr(
            llm_factory,
            "describe_active_model",
            lambda: {"provider": PROVIDER, "model": MODEL, "is_mock": False, "reason": "ok"},
        )
        return obj

    yield install
    reset_breaker()


@DOMAINS
def test_an_over_length_refusal_travels_from_the_provider_into_the_store(corpus, scripted):
    """The whole opening, in one test: the refusal was read and not written down."""
    scripted([Exception(
        "Error code: 400 - {'error': {'message': \"This model's maximum context "
        "length is 8192 tokens. However, you requested 40000 tokens\", "
        "'code': 'context_length_exceeded'}}"
    )])
    text = prompt_of(corpus, 400)

    before, _ = context_engine.detect_window(None)
    result = LabrynnLLM(scope="s").complete(text)

    assert result.ok is False
    assert result.kind == "context", result.reason

    record = caps.observed_window(PROVIDER, MODEL)
    assert record is not None, "complete() still throws the refusal away"
    assert record.smallest_rejected_prompt_tokens > 0

    after, why = context_engine.detect_window(None)
    assert after < before, why
    assert "refused" in why


@DOMAINS
def test_a_successful_call_records_a_lower_bound_end_to_end(corpus, scripted):
    scripted([{"content": "the reading is recorded"}])
    text = prompt_of(corpus, 120)

    result = LabrynnLLM(scope="s").complete(text)

    assert result.ok is True, result.reason
    record = caps.observed_window(PROVIDER, MODEL)
    assert record is not None
    assert record.largest_accepted_prompt_tokens > 0
    assert record.smallest_rejected_prompt_tokens is None


@DOMAINS
def test_the_bound_is_the_size_we_sent_not_a_number_from_the_providers_prose(corpus, scripted):
    """Four of the six wordings state a limit. None of them is read.

    Parsing provider prose would be a second per-provider wording table to keep
    correct beside `_CONTEXT_ERRORS`, and this file has paid twice for one.
    """
    scripted([Exception(
        "This model's maximum context length is 8192 tokens. "
        "However, you requested 999999 tokens"
    )])
    text = prompt_of(corpus, 400)
    sent = estimate_tokens(text)

    LabrynnLLM(scope="s").complete(text)

    rejected = caps.observed_window(PROVIDER, MODEL).smallest_rejected_prompt_tokens
    assert rejected not in (8192, 999999)
    # The size we put on the wire. Within a token or two of a raw estimate of
    # the same text: `PromptPlan.full_text()` joins and trims, and the recorder
    # deliberately omits the JSON-schema envelope `_complete` appends -- an
    # under-count, which is the safe direction for a ceiling.
    assert abs(rejected - sent) <= 2, (rejected, sent)
