"""Token accounting and budget enforcement.

Two rules this module exists to enforce:

1. ENFORCE BEFORE THE CALL. Post-hoc alerting is a spend report, not a budget:
   the tokens are already gone. `TokenLedger.refusal_reason()` is consulted at
   the single choke point in client.complete() before any provider is touched.

2. NEVER PRESENT AN ESTIMATE AS A MEASUREMENT. Provider-reported usage is
   authoritative and is the only thing marked measured=True. Counting tokens
   from the response text undercounts systematically (reasoning/thinking tokens
   bill as output but never appear in the visible text), so a fallback estimate
   is labelled as an estimate everywhere it surfaces.
"""
from __future__ import annotations

import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Any, Iterator, Optional


def estimate_tokens(text: str) -> int:
    """Provider-neutral chars/4 heuristic. ALWAYS an estimate, never a count."""
    return max(1, len(text or "") // 4)


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    calls: int = 0
    #  True  -> read off the provider's usage object
    #  False -> chars/4 estimate; must be rendered as "~" wherever shown
    measured: bool = False

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def __add__(self, other: "TokenUsage") -> "TokenUsage":
        return TokenUsage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cache_read_tokens=self.cache_read_tokens + other.cache_read_tokens,
            cache_write_tokens=self.cache_write_tokens + other.cache_write_tokens,
            calls=self.calls + other.calls,
            # An aggregate is only measured if every part was.
            measured=self.measured and other.measured,
        )

    def as_dict(self) -> dict[str, Any]:
        d = {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "cache_write_tokens": self.cache_write_tokens,
            "total_tokens": self.total_tokens,
            "calls": self.calls,
            "measured": self.measured,
        }
        return d


def usage_from_message(message: Any, prompt_text: str, response_text: str) -> TokenUsage:
    """Read provider usage off a LangChain AIMessage, else estimate honestly."""
    meta = getattr(message, "usage_metadata", None) or {}
    if meta.get("input_tokens") is not None or meta.get("output_tokens") is not None:
        details = meta.get("input_token_details") or {}
        return TokenUsage(
            input_tokens=int(meta.get("input_tokens") or 0),
            output_tokens=int(meta.get("output_tokens") or 0),
            cache_read_tokens=int(details.get("cache_read") or 0),
            cache_write_tokens=int(details.get("cache_creation") or 0),
            calls=1,
            measured=True,
        )
    return TokenUsage(
        input_tokens=estimate_tokens(prompt_text),
        output_tokens=estimate_tokens(response_text),
        calls=1,
        measured=False,
    )


@dataclass(frozen=True)
class Budget:
    """A ceiling for one logical scope (a run, usually).

    Agent workflows run 5-30x the token volume of chat, so the ceiling that
    matters is per-RUN, not per-call. max_calls bounds repair loops and retry
    storms, which are the usual way a budget is burned.

    `scope` here is only a human label for the refusal message; the accounting
    scope is the one the client was constructed with.
    """

    max_total_tokens: Optional[int] = None
    max_calls: Optional[int] = None
    scope: str = "default"

    def refusal_reason(self, spent: TokenUsage, estimated_input: int) -> Optional[str]:
        if self.max_calls is not None and spent.calls >= self.max_calls:
            return (
                f"budget refused: {spent.calls} calls already made in scope '{self.scope}' "
                f"(max_calls={self.max_calls})"
            )
        if self.max_total_tokens is not None:
            projected = spent.total_tokens + estimated_input
            if projected > self.max_total_tokens:
                return (
                    f"budget refused: {spent.total_tokens} tokens spent in scope '{self.scope}' "
                    f"+ ~{estimated_input} estimated input would exceed "
                    f"max_total_tokens={self.max_total_tokens}"
                )
        return None

    def remaining_tokens(self, spent: TokenUsage) -> Optional[int]:
        """Tokens left before the ceiling. None means THERE IS NO CEILING.

        None is not zero and must never be rendered as one: an uncapped budget
        and an exhausted one are opposite facts. Callers reserving headroom for
        a final call branch on `is None` first (see `AgentLoop._headroom`).

        Lives here rather than in the caller because `refusal_reason` already
        owns the arithmetic that decides "would this fit"; a second subtraction
        written beside the loop is the copy that drifts when either ceiling
        changes meaning.
        """
        if self.max_total_tokens is None:
            return None
        return self.max_total_tokens - spent.total_tokens

    # No `remaining_calls` companion: the call ceiling has no reserve to
    # compute, and a run that exhausts it is caught by the same backstop as any
    # other budget refusal (`AgentLoop.run` -> `classify_stop` ->
    # `_finish_partial`). A second accessor with no caller is the kind of
    # symmetry that reads as an API and is really dead code.

class TokenLedger:
    """Per-scope running totals. Thread-safe: FastAPI runs sync work in a pool."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._totals: dict[str, TokenUsage] = {}

    def record(self, scope: str, usage: TokenUsage) -> TokenUsage:
        with self._lock:
            current = self._totals.get(scope, TokenUsage(measured=True))
            merged = current + usage
            self._totals[scope] = merged
            return merged

    def totals(self, scope: str) -> TokenUsage:
        with self._lock:
            return self._totals.get(scope, TokenUsage(measured=True, calls=0))

    def all_totals(self) -> dict[str, TokenUsage]:
        with self._lock:
            return dict(self._totals)

    def reset(self, scope: Optional[str] = None) -> None:
        with self._lock:
            if scope is None:
                self._totals.clear()
            else:
                self._totals.pop(scope, None)

    def refusal_reason(self, budget: Optional[Budget], scope: str, estimated_input: int) -> Optional[str]:
        if budget is None:
            return None
        return budget.refusal_reason(self.totals(scope), estimated_input)


# Process-wide ledger. Scope keys are "<project_id>/<run_id>" by convention.
LEDGER = TokenLedger()

@contextmanager
def turn_scope(label: str) -> Iterator[str]:
    """A budget bucket for ONE turn, discarded when that turn ends.

    The ledger accumulates per scope for the life of the process, so a fixed
    label ("understanding", "planner") turns max_calls into a LIFETIME cap: the
    third message of a session is refused and the engine silently degrades to
    its offline path, with no way to recover short of a restart. That failure is
    invisible — the caller just sees method="heuristic".

    A per-turn engine wants max_calls to bound the retry/repair loop within the
    turn, which is what a fresh bucket per turn gives it. Run-scoped work keeps
    using the "<project_id>/<run_id>" convention, where a cumulative ceiling is
    exactly the point.
    """
    key = f"{label}:{uuid.uuid4().hex}"
    try:
        yield key
    finally:
        LEDGER.reset(key)


__all__ = [
    "Budget", "TokenLedger", "TokenUsage", "LEDGER",
    "estimate_tokens", "usage_from_message", "replace", "turn_scope",
]
