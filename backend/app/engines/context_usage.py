"""Where the window actually went, by category, on the call just assembled.

The question this answers
-------------------------
"964.1k / 1.0M tokens (96%)" is only useful if the next line says WHAT the 96%
is. A run that fills a million-token window with tool specifications and a run
that fills it with measured observations are in completely different states,
and both report 96%. So the unit here is not the total: it is the per-category
row, derived from the blocks that were actually sent.

Derived, never enumerated
-------------------------
Every number below comes from `PromptPlan.parts()` -- the blocks themselves,
each carrying its own label. There is deliberately no table in this file
listing "the categories a prompt contains". Such a table is the recurring
defect in this codebase: one fact written down twice, drifting the moment
either copy changes, with both halves continuing to work. `CATEGORIES` here
orders and titles rows for display; a label that appears in a prompt and not in
that dict still gets a row (titled from the label), and a category in the dict
with no block reports zero. Neither can lie about what was sent.

Two clocks, not one
-------------------
`window` is per CALL: this prompt against this model's input limit. It resets
every turn, because the agent loop rebuilds its prompt rather than appending to
a transcript.

`spend` is per RUN: cumulative tokens billed across every call so far, against
the run budget. It only ever goes up.

Conflating them is how a product tells a user "96% full" about a window that
empties in two seconds, or "3% used" about a budget that is nearly gone. Both
are reported; neither is presented as the other.

The compaction buffer
---------------------
Room held back so that compacting the context is still possible when the window
is nearly full. Compaction has to read what it is compacting, so a window
allowed to fill to its own ceiling cannot be compacted at all -- the operation
that saves the run needs the room the run just spent. It is reserved up front
and shown as its own row, the way an output reserve is, because a reserve that
is invisible looks like waste.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from app.engines.context_engine import (
    DEFAULT_OUTPUT_RESERVE,
    detect_token_counter,
    detect_window,
    estimate_tokens,
)

# ----------------------------------------------------------------------
# CATEGORY LABELS
#
# These constants exist so the assembler and this module cannot disagree about
# spelling -- `Section(CAT_HISTORY, ...)` is checked by the interpreter,
# `Section("histroy", ...)` is not. They are NOT a declaration of what a prompt
# contains; that is only ever the blocks.
# ----------------------------------------------------------------------
CAT_SYSTEM = "system"
CAT_TOOLS = "tools"
CAT_SCHEMA = "schema"
CAT_OBJECTIVE = "objective"
CAT_STATE = "state"
CAT_RELATIONSHIPS = "relationships"
CAT_RECALL = "recall"
CAT_PLAN = "plan"
CAT_HANDOFF = "handoff"
CAT_HISTORY = "history"
CAT_AFFORDANCES = "affordances"
CAT_INSTRUCTION = "instruction"

#: Display order and title. Ordering is the reading order of the prompt itself,
#: so a reader scanning the panel is walking the prompt top to bottom.
CATEGORIES: dict[str, str] = {
    CAT_SYSTEM: "System prompt",
    CAT_TOOLS: "Tool specifications",
    CAT_SCHEMA: "Action schema",
    CAT_OBJECTIVE: "Objective",
    CAT_STATE: "Workspace state",
    CAT_RELATIONSHIPS: "Relationships",
    CAT_RECALL: "Recalled memory",
    CAT_PLAN: "Plan & hypotheses",
    CAT_HANDOFF: "Handoff (compacted)",
    CAT_HISTORY: "Observations",
    CAT_AFFORDANCES: "Affordances",
    CAT_INSTRUCTION: "Instruction",
}

#: Fraction of the window held back so compaction can still run when the window
#: is nearly full. 3% of 1M is 30,000 tokens -- enough to read a compacted
#: digest and write a replacement. Floored so a small window still gets a usable
#: buffer, and capped so a huge window does not park 50k doing nothing.
COMPACTION_FRACTION = 0.03
COMPACTION_MIN = 2_000
COMPACTION_MAX = 40_000


def compaction_buffer(window: int) -> int:
    return int(min(COMPACTION_MAX, max(COMPACTION_MIN, window * COMPACTION_FRACTION)))


def _title(label: str) -> str:
    return CATEGORIES.get(label) or label.replace("_", " ").capitalize()


@dataclass(frozen=True)
class CategoryUsage:
    """One row of the panel."""

    label: str
    title: str
    tokens: int
    #: Of `tokens`, how many sit in the cacheable prefix. A category that is
    #: entirely stable is paid once per run; an identical token count that is
    #: entirely volatile is paid on every turn. Same row, different bill.
    stable_tokens: int
    blocks: int
    share: float  # of the window, 0..1

    @property
    def volatile_tokens(self) -> int:
        return self.tokens - self.stable_tokens

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "title": self.title,
            "tokens": self.tokens,
            "stableTokens": self.stable_tokens,
            "volatileTokens": self.volatile_tokens,
            "blocks": self.blocks,
            "share": round(self.share, 5),
        }


@dataclass(frozen=True)
class RunSpend:
    """The other clock: cumulative tokens billed for this run.

    `remaining` is None when the run has NO ceiling, which is not zero and must
    never render as zero -- an uncapped run and an exhausted one are opposite
    facts (the same rule `Budget.remaining_tokens` documents).
    """

    tokens: int = 0
    calls: int = 0
    ceiling: Optional[int] = None
    max_calls: Optional[int] = None
    measured: bool = False
    #: Tokens the provider said it served from ITS cache, this run.
    #:
    #: MEASURED, not inferred from where a block sits in the prompt. The panel
    #: used to label every stable row "cached" on the strength of it being in
    #: the cacheable prefix -- a structural claim that says nothing about
    #: whether the provider actually cached it. On gemini-3.6-flash it does
    #: not: four byte-identical prompts back to back, `cache_read: 0` on all
    #: four, reported by the provider itself. The prefix is 3,722 tokens and
    #: stable, so nothing about the prompt is the cause.
    #:
    #: Reporting "cached" while paying full price for every token is the kind
    #: of comfortable wrong number this panel exists to replace.
    cache_read_tokens: int = 0

    @property
    def remaining(self) -> Optional[int]:
        return None if self.ceiling is None else max(0, self.ceiling - self.tokens)

    @property
    def cache_hit_rate(self) -> Optional[float]:
        """Share of input tokens the provider served from cache. None = no calls.

        None rather than 0.0 before any call, for the reason every tri-state in
        this codebase exists: "nothing measured yet" and "measured, and it is
        zero" are different facts, and only the second is a problem.
        """
        return None if not self.calls else (self.cache_read_tokens / max(1, self.tokens))

    @property
    def share(self) -> Optional[float]:
        if not self.ceiling:
            return None
        return min(1.0, self.tokens / self.ceiling)

    def to_dict(self) -> dict[str, Any]:
        return {
            "tokens": self.tokens,
            "calls": self.calls,
            "ceiling": self.ceiling,
            "maxCalls": self.max_calls,
            "remaining": self.remaining,
            "share": None if self.share is None else round(self.share, 5),
            "measured": self.measured,
            "cacheReadTokens": self.cache_read_tokens,
            "cacheHitRate": (None if self.cache_hit_rate is None
                             else round(self.cache_hit_rate, 5)),
        }


@dataclass
class ContextUsage:
    """The panel. One call's window, broken down, plus the run's cumulative spend."""

    window: int = 0
    window_source: str = ""
    categories: list[CategoryUsage] = field(default_factory=list)
    output_reserve: int = 0
    compaction_reserve: int = 0
    spend: RunSpend = field(default_factory=RunSpend)
    #: True when an exact provider tokenizer produced these counts. False means
    #: they are estimates, and the panel says so rather than implying precision
    #: it does not have.
    exact: bool = False

    # -- derived ------------------------------------------------------
    @property
    def content_tokens(self) -> int:
        return sum(c.tokens for c in self.categories)

    @property
    def used_tokens(self) -> int:
        """Everything the window is committed to, reserves included."""
        return self.content_tokens + self.output_reserve + self.compaction_reserve

    @property
    def free_tokens(self) -> int:
        return max(0, self.window - self.used_tokens)

    @property
    def share(self) -> float:
        return 0.0 if not self.window else min(1.0, self.used_tokens / self.window)

    @property
    def over_window(self) -> int:
        """Tokens by which this prompt EXCEEDS the window. 0 when it fits.

        Reported rather than raised: the provider is the authority on its own
        limit, and refusing a call on our own estimate would reject valid work
        on a counting error. A non-zero value here is the signal to compact.
        """
        return max(0, self.used_tokens - self.window)

    @property
    def stable_tokens(self) -> int:
        return sum(c.stable_tokens for c in self.categories)

    @property
    def volatile_tokens(self) -> int:
        return self.content_tokens - self.stable_tokens

    def category(self, label: str) -> Optional[CategoryUsage]:
        return next((c for c in self.categories if c.label == label), None)

    # -- construction -------------------------------------------------
    @classmethod
    def measure(
        cls,
        plan: Any,
        *,
        schema_tokens: int = 0,
        llm: Any = None,
        window: Optional[int] = None,
        window_source: str = "",
        output_reserve: int = DEFAULT_OUTPUT_RESERVE,
        spend: Optional[RunSpend] = None,
        counter: Optional[Callable[[str], int]] = None,
    ) -> "ContextUsage":
        """Measure an assembled `PromptPlan`.

        `schema_tokens` is passed in rather than read off the plan because the
        wire schema is not a prompt block -- the client appends it to the
        request as a native structured-output field. It is still input the
        provider bills for, so a panel that omits it under-reports by whatever
        the schema costs (measured: ~1,986 tokens on the agent loop's action
        schema, a third of the prompt). It is charged to CAT_SCHEMA as stable,
        because it rides the same cacheable prefix.
        """
        if counter is None:
            counter = detect_token_counter(llm)
        if window is None:
            window, window_source = detect_window(llm)

        totals: dict[str, list[int]] = {}
        for zone, label, text in plan.parts():
            n = estimate_tokens(text, counter)
            row = totals.setdefault(label, [0, 0, 0])
            row[0] += n
            if zone == "stable":
                row[1] += n
            row[2] += 1

        if schema_tokens > 0:
            row = totals.setdefault(CAT_SCHEMA, [0, 0, 0])
            row[0] += schema_tokens
            row[1] += schema_tokens
            row[2] += 1

        order = list(CATEGORIES)
        def rank(label: str) -> tuple[int, str]:
            # Known labels in reading order; anything else after them, by name,
            # so an unlabelled or newly-added block is visible rather than lost.
            return (order.index(label), "") if label in order else (len(order), label)

        rows = [
            CategoryUsage(
                label=label,
                title=_title(label),
                tokens=t,
                stable_tokens=s,
                blocks=b,
                share=0.0 if not window else t / window,
            )
            for label, (t, s, b) in sorted(totals.items(), key=lambda kv: rank(kv[0]))
        ]

        return cls(
            window=window,
            window_source=window_source,
            categories=rows,
            output_reserve=output_reserve,
            compaction_reserve=compaction_buffer(window),
            spend=spend or RunSpend(),
            exact=counter is not None,
        )

    # -- output -------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "window": self.window,
            "windowSource": self.window_source,
            "exact": self.exact,
            "categories": [c.to_dict() for c in self.categories],
            "contentTokens": self.content_tokens,
            "stableTokens": self.stable_tokens,
            "volatileTokens": self.volatile_tokens,
            "outputReserve": self.output_reserve,
            "compactionReserve": self.compaction_reserve,
            "usedTokens": self.used_tokens,
            "freeTokens": self.free_tokens,
            "share": round(self.share, 5),
            "overWindow": self.over_window,
            "spend": self.spend.to_dict(),
        }

    def render(self) -> str:
        """The panel as text, for a terminal and for the logs."""
        def k(n: int) -> str:
            if n >= 1_000_000:
                return f"{n / 1_000_000:.2f}M"
            if n >= 1_000:
                return f"{n / 1_000:.1f}k"
            return str(n)

        lines = [
            f"CONTEXT  {k(self.used_tokens)} / {k(self.window)} tokens "
            f"({self.share * 100:.0f}%)"
            + ("" if self.exact else "  ~estimated")
            + (f"  OVER BY {k(self.over_window)}" if self.over_window else ""),
            f"  window from: {self.window_source}",
        ]
        for c in self.categories:
            if not c.tokens:
                continue
            # "cacheable", never "cached". Sitting in the stable prefix makes a
            # block ELIGIBLE; whether the provider actually served it from
            # cache is `spend.cache_hit_rate`, and on the measured provider it
            # is zero. The old wording claimed a saving that was not happening.
            cacheable = " cacheable" if c.stable_tokens == c.tokens else (
                f" {k(c.stable_tokens)} cacheable" if c.stable_tokens else "")
            lines.append(f"  {c.title:<22} {k(c.tokens):>8}  {c.share * 100:4.1f}%{cacheable}")
        lines.append(f"  {'Output reserve':<22} {k(self.output_reserve):>8}")
        lines.append(f"  {'Compaction buffer':<22} {k(self.compaction_reserve):>8}")
        lines.append(f"  {'Free':<22} {k(self.free_tokens):>8}  "
                     f"{(self.free_tokens / self.window * 100) if self.window else 0:4.1f}%")
        if self.spend.calls:
            ceiling = "no ceiling" if self.spend.ceiling is None else k(self.spend.ceiling)
            lines.append(
                f"  RUN SPEND: {k(self.spend.tokens)} / {ceiling} over "
                f"{self.spend.calls} calls"
            )
            rate = self.spend.cache_hit_rate
            if rate is not None:
                note = "" if rate > 0 else (
                    "  — the prefix is cacheable and the provider is not caching it; "
                    "every token is being paid for in full"
                )
                lines.append(
                    f"  CACHE: {k(self.spend.cache_read_tokens)} of "
                    f"{k(self.spend.tokens)} served from cache ({rate * 100:.0f}%){note}"
                )
        return "\n".join(lines)


def run_spend(scope: str, budget: Any = None) -> RunSpend:
    """This run's cumulative spend, read from the process ledger."""
    from app.engines.llm import LEDGER

    spent = LEDGER.totals(scope)
    return RunSpend(
        tokens=spent.total_tokens,
        calls=spent.calls,
        ceiling=getattr(budget, "max_total_tokens", None),
        max_calls=getattr(budget, "max_calls", None),
        measured=bool(getattr(spent, "measured", False)),
        cache_read_tokens=int(getattr(spent, "cache_read_tokens", 0) or 0),
    )


def over_budget_categories(usage: ContextUsage, limit: int = 3) -> list[CategoryUsage]:
    """The biggest rows, largest first. What to cut, when something must be cut."""
    return sorted(usage.categories, key=lambda c: c.tokens, reverse=True)[:limit]
