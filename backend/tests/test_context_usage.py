"""The context panel must describe the prompt that was actually sent.

Every test here is written to FAIL if the panel and the assembler drift apart,
because that drift is the whole failure mode: a panel that reports categories
the prompt no longer has, or misses ones it gained, is worse than no panel --
it is a confident wrong answer to "why is the window full".
"""
import json

import pytest

from app.engines import agent_loop
from app.engines.context_engine import DEFAULT_WINDOW_TOKENS, detect_window
from app.engines.context_usage import (
    CATEGORIES,
    CAT_HISTORY,
    CAT_SCHEMA,
    CAT_SYSTEM,
    ContextUsage,
    RunSpend,
    compaction_buffer,
    over_budget_categories,
)
from app.engines.llm import PromptPlan, Section


# ----------------------------------------------------------------------
# Section: a labelled block must still BE the string
# ----------------------------------------------------------------------
def test_a_section_is_indistinguishable_from_its_text():
    """The whole design rests on this. If a Section stops being a str, every
    existing `"\\n".join(blocks)` in the codebase renders `Section(...)` repr
    into the prompt, and the model is sent Python source."""
    s = Section(CAT_HISTORY, "STEP 1: profile_dataset")
    assert s == "STEP 1: profile_dataset"
    assert "\n".join([s, "x"]) == "STEP 1: profile_dataset\nx"
    assert len(s) == len("STEP 1: profile_dataset")
    assert s.upper().startswith("STEP")
    assert s.label == CAT_HISTORY


def test_an_unlabelled_block_is_reported_not_hidden():
    """A plain string in the prompt must still cost something visible. Silently
    dropping it is how a category of spend becomes invisible."""
    plan = PromptPlan(volatile=["a bare block with no category at all"])
    usage = ContextUsage.measure(plan, window=10_000)
    labels = [c.label for c in usage.categories]
    assert "unlabelled" in labels
    assert usage.content_tokens > 0


def test_rendering_is_byte_identical_whether_or_not_blocks_are_labelled():
    """Labelling must change the accounting and nothing else."""
    text = ["alpha", "beta", "gamma"]
    plain = PromptPlan(stable=list(text))
    labelled = PromptPlan(stable=[Section(CAT_SYSTEM, t) for t in text])
    assert plain.stable_text() == labelled.stable_text()
    assert plain.full_text() == labelled.full_text()
    assert plain.stable_fingerprint() == labelled.stable_fingerprint()


# ----------------------------------------------------------------------
# The accounting
# ----------------------------------------------------------------------
def test_every_block_is_counted_exactly_once():
    plan = PromptPlan(
        stable=[Section(CAT_SYSTEM, "s" * 400)],
        volatile=[Section(CAT_HISTORY, "h" * 800)],
    )
    usage = ContextUsage.measure(plan, window=100_000)
    assert usage.content_tokens == sum(c.tokens for c in usage.categories)
    assert usage.category(CAT_SYSTEM).stable_tokens == usage.category(CAT_SYSTEM).tokens
    # A volatile block is paid every turn; reporting it as cached would be a lie
    # about the bill.
    assert usage.category(CAT_HISTORY).stable_tokens == 0


def test_the_wire_schema_is_charged_even_though_it_is_not_a_prompt_block():
    """Measured at ~1,986 tokens for the real action schema -- about a third of
    a small prompt. A panel that omits it under-reports by exactly that."""
    plan = PromptPlan(volatile=[Section(CAT_HISTORY, "x" * 40)])
    without = ContextUsage.measure(plan, window=100_000)
    with_schema = ContextUsage.measure(plan, schema_tokens=1_986, window=100_000)
    assert with_schema.content_tokens - without.content_tokens == 1_986
    assert with_schema.category(CAT_SCHEMA).stable_tokens == 1_986


def test_free_space_accounts_for_both_reserves():
    plan = PromptPlan(volatile=[Section(CAT_HISTORY, "x" * 4_000)])
    usage = ContextUsage.measure(plan, window=100_000, output_reserve=2_000)
    assert usage.used_tokens == usage.content_tokens + 2_000 + usage.compaction_reserve
    assert usage.free_tokens == 100_000 - usage.used_tokens
    assert usage.free_tokens + usage.used_tokens == usage.window


def test_over_window_is_reported_and_never_negative():
    plan = PromptPlan(volatile=[Section(CAT_HISTORY, "x" * 80_000)])
    usage = ContextUsage.measure(plan, window=10_000)
    assert usage.over_window > 0
    assert usage.free_tokens == 0          # not a negative number rendered as room
    assert usage.share == 1.0              # clamped, never 400%

    fits = ContextUsage.measure(PromptPlan(volatile=["x" * 40]), window=100_000)
    assert fits.over_window == 0


def test_the_largest_categories_are_what_gets_offered_for_cutting():
    plan = PromptPlan(volatile=[
        Section(CAT_HISTORY, "h" * 8_000),
        Section(CAT_SYSTEM, "s" * 400),
    ])
    biggest = over_budget_categories(ContextUsage.measure(plan, window=50_000), limit=1)
    assert biggest[0].label == CAT_HISTORY


def test_an_uncapped_run_reports_no_remaining_not_zero_remaining():
    """An uncapped budget and an exhausted one are opposite facts. Rendering
    None as 0 tells a user their run is out of tokens when it has no ceiling."""
    assert RunSpend(tokens=500, calls=2, ceiling=None).remaining is None
    assert RunSpend(tokens=500, calls=2, ceiling=None).share is None
    assert RunSpend(tokens=500, calls=2, ceiling=2_000).remaining == 1_500


def test_the_panel_serialises_and_renders_without_a_model():
    plan = PromptPlan(stable=[Section(CAT_SYSTEM, "rules")],
                      volatile=[Section(CAT_HISTORY, "step")])
    usage = ContextUsage.measure(plan, window=1_000_000,
                                 window_source="registry row for google/x")
    blob = json.dumps(usage.to_dict())          # must be API-serialisable
    assert "windowSource" in blob
    text = usage.render()
    assert "1.00M" in text and "System prompt" in text


def test_the_compaction_buffer_is_bounded_at_both_ends():
    """Compaction needs room to read what it is compacting. A tiny window still
    gets a usable buffer; a huge one does not park 50k doing nothing."""
    assert compaction_buffer(8_000) == 2_000              # floored
    assert compaction_buffer(1_000_000) == 30_000         # 3%
    assert compaction_buffer(100_000_000) == 40_000       # capped


# ----------------------------------------------------------------------
# The tripwire: the panel and the assembler cannot drift
# ----------------------------------------------------------------------
def test_every_block_the_real_assembler_emits_carries_a_known_category():
    """THE drift guard.

    `compressed_rules` is the assembler's own stable half. If someone adds a
    block there -- or anywhere in `_next_action` -- without a category, it
    lands in the panel as `unlabelled` and this fails, naming the block. That
    is the point: an unlabelled kilobyte in the window is a block nobody has
    decided the cost of.
    """
    blocks = agent_loop.compressed_rules(set(agent_loop.ACTION_SCHEMA["properties"]["tool"]["enum"]))
    unlabelled = [str(b)[:60] for b in blocks if not hasattr(b, "label")]
    assert not unlabelled, f"un-categorised system blocks: {unlabelled}"
    unknown = {b.label for b in blocks} - set(CATEGORIES)
    assert not unknown, f"categories with no display row: {unknown}"


def test_the_category_table_cannot_silently_lose_a_label_the_prompt_uses():
    """Mutation check, run as a check rather than described.

    Hide a category from the display table and the row must STILL appear --
    titled from its label -- rather than vanishing from the accounting. A panel
    whose totals depend on a display table is a panel that can be made to lie
    by editing a title.
    """
    plan = PromptPlan(volatile=[Section("a_category_nobody_declared", "x" * 400)])
    usage = ContextUsage.measure(plan, window=50_000)
    row = usage.category("a_category_nobody_declared")
    assert row is not None and row.tokens > 0
    assert row.title == "A category nobody declared"
    assert usage.content_tokens == row.tokens


# ----------------------------------------------------------------------
# The window
# ----------------------------------------------------------------------
def test_an_operator_override_beats_the_registry(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "CONTEXT_WINDOW_TOKENS", 128_000, raising=False)
    window, source = detect_window(None)
    assert window == 128_000
    assert "CONTEXT_WINDOW_TOKENS" in source


def test_a_client_that_reports_its_own_window_beats_the_override(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "CONTEXT_WINDOW_TOKENS", 128_000, raising=False)

    class Client:
        max_input_tokens = 1_000_000

    window, source = detect_window(Client())
    assert (window, source) == (1_000_000, "llm.max_input_tokens")


def test_an_unknown_model_falls_back_conservatively_rather_than_guessing(monkeypatch):
    """Never name-sniffing. With nothing to go on the answer is the small
    number, because over-filling a window that turns out to be small truncates
    a call and under-filling only costs a little recall."""
    from app.config import settings

    monkeypatch.setattr(settings, "CONTEXT_WINDOW_TOKENS", 0, raising=False)
    monkeypatch.setattr(
        "app.engines.llm.capabilities.active_window_tokens",
        lambda: (None, "no provider is active"),
    )
    window, _ = detect_window(None)
    assert window == DEFAULT_WINDOW_TOKENS


def test_the_registry_window_actually_reaches_the_budget(monkeypatch):
    """The bug this closes: two modules knew the window and were not connected,
    so `detect_window` returned 32,000 on every provider Labrynn ships with."""
    from app.config import settings

    monkeypatch.setattr(settings, "CONTEXT_WINDOW_TOKENS", 0, raising=False)
    monkeypatch.setattr(
        "app.engines.llm.capabilities.active_window_tokens",
        lambda: (1_000_000, "registry row for google/gemini-3.6-flash"),
    )
    window, source = detect_window(None)
    assert window == 1_000_000
    assert "gemini" in source


# ----------------------------------------------------------------------
# THE CACHE, reported as measured rather than as hoped
# ----------------------------------------------------------------------
def test_a_stable_block_is_called_cacheable_not_cached():
    """Sitting in the stable prefix makes a block ELIGIBLE for caching. It says
    nothing about whether the provider actually served it from cache.

    MEASURED on gemini-3.6-flash: four byte-identical 3,722-token prompts, back
    to back, `input_token_details.cache_read: 0` on all four -- the provider's
    own number. The panel labelled those rows "cached" the whole time, claiming
    a saving that was not happening.
    """
    plan = PromptPlan(stable=[Section(CAT_SYSTEM, "rules" * 200)])
    text = ContextUsage.measure(plan, window=100_000).render()
    assert "cacheable" in text
    assert "cached" not in text.replace("cacheable", "")


def test_a_zero_hit_rate_is_stated_not_implied():
    plan = PromptPlan(stable=[Section(CAT_SYSTEM, "rules" * 200)])
    usage = ContextUsage.measure(plan, window=100_000, spend=RunSpend(
        tokens=20_000, calls=4, cache_read_tokens=0,
    ))
    text = usage.render()
    assert "CACHE:" in text
    assert "not caching it" in text, "a zero hit rate must be said out loud"
    assert usage.spend.cache_hit_rate == 0.0


def test_a_real_hit_rate_is_reported_without_the_warning():
    usage = ContextUsage.measure(
        PromptPlan(stable=[Section(CAT_SYSTEM, "x" * 400)]), window=100_000,
        spend=RunSpend(tokens=20_000, calls=4, cache_read_tokens=15_000),
    )
    assert usage.spend.cache_hit_rate == 0.75
    text = usage.render()
    assert "75%" in text and "not caching it" not in text


def test_no_calls_yet_is_not_a_zero_hit_rate():
    """Tri-state again: "nothing measured" and "measured, and it is zero" are
    different facts, and only the second is a problem to report."""
    assert RunSpend(tokens=0, calls=0).cache_hit_rate is None
    assert RunSpend(tokens=100, calls=1, cache_read_tokens=0).cache_hit_rate == 0.0
