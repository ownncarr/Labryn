"""Token-budgeted context assembly for the Labrynn harness.

Why this file has this shape
----------------------------
It replaces a dead assembler that concatenated whatever it was handed: no token
accounting, no truncation, no report. Rebuilt around three non-negotiable rules.

1. Nothing is cut silently. Every trim and every dropped section is recorded in
   ``AssembledContext.dropped``, and a truncated observation carries an inline
   ``[truncated: ...]`` marker. Silent truncation is this subsystem's fabrication
   risk: a caller reasoning over half an evidence block cannot tell that it did.
2. Identifiers, not payloads. A dataset is a name plus a schema summary; a
   finding is an id plus a title plus its measured impact. Rows and raw stdout
   stay in the store and on disk, and the context carries pointers to them.
3. No LLM is required. Everything here is a pure function over dicts. When a
   model IS configured it may APPEND a clearly labelled narrative to a
   compaction; it may never replace the deterministic rows, because those rows
   are the measured record and the narrative is not.

Ordering follows the position-bias evidence (Chroma "Context Rot", 18 models):
critical context at both ends, filler in the middle -- objective, the handoff
(when the previous context was cleared rather than compacted) and the dataset
first, findings / compacted history / ruled-out hypotheses in the middle, then
the active hypothesis, the latest observation, and the instruction last.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from app.config import settings

# Conservative window used when nothing tells us what the model can take.
# Deliberately NOT a lookup keyed on model name: guessing 200k from the string
# "claude" is version sniffing, and it over-fills the window of whatever model
# actually answers. Under-filling only costs a little recall.
DEFAULT_WINDOW_TOKENS = 32_000
DEFAULT_OUTPUT_RESERVE = 2_000
# Leave headroom rather than filling to the brim: degradation starts well below
# the hard limit, and an under-estimated count must not truncate mid-call.
DEFAULT_UTILIZATION = 0.85

DIGEST_HEADER = "=== RUN DIGEST (extracted from store; no model summarization) ==="

_MAX_LINE_CHARS = 400  # one 5 MB line is still one line; clip by chars too.


# ----------------------------------------------------------------------
# TOKEN ACCOUNTING
# ----------------------------------------------------------------------
def estimate_tokens(text: str, counter: Optional[Callable[[str], int]] = None) -> int:
    """Estimate tokens. Over-estimating is safe; under-estimating truncates.

    ``counter`` is an exact tokenizer supplied by the abstraction layer when the
    configured provider exposes one. No tokenizer dependency is imported here.
    """
    if not text:
        return 0
    if counter is not None:
        try:
            n = int(counter(text))
            if n > 0:
                return n
        except Exception:
            pass  # a provider counter that raises must not break budgeting
    words = len(text.split())
    return max(len(text) // 4, int(words * 1.3), 1)


_WINDOW_ATTRS = ("max_input_tokens", "context_window", "max_context_tokens", "n_ctx")


def detect_window(llm: Any = None) -> tuple[int, str]:
    """How much room this model has, and where the number came from.

    Resolution order, most specific first:

      1. the llm OBJECT's own attribute -- a caller holding a configured client
         is the authority on that client;
      2. `settings.CONTEXT_WINDOW_TOKENS` -- the operator's explicit override,
         above the registry because an operator running a 128k deployment of a
         1M-window model id has to be able to say so;
      3. the capability registry for the ACTIVE provider/model;
      4. the conservative default;
      then 5. the OBSERVED bound clamps whatever 3 or 4 produced.

    WHERE `observed` SITS, AND WHY. It outranks the catalogue and the default
    and it loses to the override and the live object. The catalogue is a
    vendored snapshot of what a model id USUALLY means; an observation is what
    this endpoint actually did with a real prompt, so it is strictly better
    evidence and it wins. The override is the operator SAYING what their
    deployment is -- an operator running a 128k deployment of a 1M-window model
    id has to be able to say so and be obeyed, and a harness that silently
    overrode a configured value would be unconfigurable. The llm object's own
    attribute is the same argument one level closer to the wire.

    That leaves one uncomfortable case and it is handled rather than hidden:
    when the operator's override is CONTRADICTED by a refusal, the override
    still wins and the contradiction is logged at WARNING naming both numbers.
    Swallowing the only piece of ground truth in the system silently would be
    worse than either outcome.

    Steps 2 and 3 are new, and without them this function could only ever
    return step 4. None of the LangChain chat classes set any of `_WINDOW_ATTRS`,
    so every window in the product was 32,000 regardless of what was running --
    and since the sub-budgets are fractions of this, every one of them was
    sized for 3% of a 1M window. Never name-sniffing: step 3 is a lookup in a
    vendored table keyed on the resolved id, not `if "gemini" in model`.
    """
    for attr in _WINDOW_ATTRS:
        value = getattr(llm, attr, None)
        if isinstance(value, int) and value > 0:
            return value, f"llm.{attr}"

    override = getattr(settings, "CONTEXT_WINDOW_TOKENS", 0)
    if isinstance(override, int) and override > 0:
        _warn_if_contradicted(override)
        return override, "settings.CONTEXT_WINDOW_TOKENS"

    window, why = DEFAULT_WINDOW_TOKENS, "conservative default (model window unknown)"
    try:
        from app.engines.llm.capabilities import active_window_tokens

        found, found_why = active_window_tokens()
        if found:
            window, why = found, found_why
    except Exception:  # capability lookup must never break budgeting
        pass

    try:
        from app.engines.llm.capabilities import clamp_to_observed

        clamped, clamped_why = clamp_to_observed(window, why)
        if clamped:
            window, why = clamped, clamped_why
    except Exception:  # an empty or unreadable store must never break budgeting
        pass

    return window, why


def _warn_if_contradicted(override: int) -> None:
    """Say so when the operator's explicit window disagrees with a refusal.

    The override still wins -- see `detect_window`. What must not happen is the
    only piece of ground truth in the system disappearing silently, leaving an
    operator with a run that dies every time and a configured number that looks
    authoritative.
    """
    try:
        from app.engines import llm_factory
        from app.engines.llm.capabilities import observed_window

        snapshot = llm_factory.describe_active_model()
        provider = str(snapshot.get("provider") or "none")
        if provider in ("none", "mock"):
            return
        record = observed_window(provider, snapshot.get("model"))
        rejected = getattr(record, "smallest_rejected_prompt_tokens", None)
        if rejected and override >= rejected:
            import logging

            logging.getLogger("labrynn.context").warning(
                "settings.CONTEXT_WINDOW_TOKENS=%d is at or above a prompt size "
                "%s/%s actually refused (%d tokens). The override still wins; "
                "lower it if runs keep failing on prompt length.",
                override, provider, snapshot.get("model"), rejected,
            )
    except Exception:
        pass


def detect_token_counter(llm: Any = None) -> Optional[Callable[[str], int]]:
    """Return the model's own token counter if it actually works, else None."""
    fn = getattr(llm, "get_num_tokens", None)
    if not callable(fn):
        return None
    try:
        probe = fn("labrynn token probe")
    except Exception:
        return None
    return fn if isinstance(probe, int) and probe > 0 else None


@dataclass
class ContextBudget:
    """One derivation of "how much room is there", for every caller of it.

    There used to be two. `context.default_budget_tokens()` spent
    ``(window - output_reserve) * utilization`` on the transcript, while its own
    consumer capped the whole call at ``window * utilization`` and then had to
    carry a fixed system prompt and JSON schema on top of it. Measured on the
    default 32k window: the transcript could cost 25,500, the call was capped at
    27,200, and `understanding`'s fixed prompt was 1,952 — larger than the 1,700
    of headroom between them. So once a transcript filled, the understanding
    call was refused ARITHMETICALLY, on every subsequent turn, for the life of
    the workspace, and every gate that reads its output defaulted open.

    Two numbers come out of this object and they cannot collide, because one is
    defined by subtracting the other's cost:

        input_ceiling  the hard cap on ONE prompt: everything the window has
                       left once the answer's own space is reserved.
        available      what CONTENT may occupy, at `utilization` of that — the
                       remainder is deliberate slack for the small blocks a
                       caller appends after assembly (style measurements, a
                       screening block, the user's own message).

    `for_prompt(stable_tokens)` is the constructor a caller with a fixed system
    prompt should use: its `available` is what is left for assembled context
    AFTER that prompt is paid for.
    """

    window: int = DEFAULT_WINDOW_TOKENS
    output_reserve: int = DEFAULT_OUTPUT_RESERVE
    tool_schema_reserve: int = 0  # tool schemas are a real line item, not zero by nature
    #: The caller's own fixed prompt (system text + JSON schema), measured by the
    #: caller rather than guessed here. Charged before anything else.
    prompt_reserve: int = 0
    utilization: float = DEFAULT_UTILIZATION
    window_source: str = "default"

    @property
    def input_ceiling(self) -> int:
        """The largest prompt this window can take, reserving room for the reply."""
        return max(0, self.window - self.output_reserve - self.tool_schema_reserve)

    @property
    def available(self) -> int:
        return max(0, int(self.input_ceiling * self.utilization) - self.prompt_reserve)

    @classmethod
    def detect(
        cls,
        llm: Any = None,
        window: Optional[int] = None,
        output_reserve: Optional[int] = None,
        tool_schema_reserve: int = 0,
        prompt_reserve: int = 0,
        utilization: float = DEFAULT_UTILIZATION,
    ) -> "ContextBudget":
        source = "explicit"
        if window is None:
            window, source = detect_window(llm)
        return cls(
            window=window,
            output_reserve=DEFAULT_OUTPUT_RESERVE if output_reserve is None else output_reserve,
            tool_schema_reserve=tool_schema_reserve,
            prompt_reserve=max(0, int(prompt_reserve)),
            utilization=utilization,
            window_source=source,
        )

    @classmethod
    def for_prompt(cls, stable_tokens: int, llm: Any = None, **kwargs: Any) -> "ContextBudget":
        """Room left for assembled context, once a caller's fixed prompt is paid.

        `stable_tokens` is measured from the caller's own SYSTEM text and schema
        — never a constant here, because a constant would go stale the first
        time either of them is edited.
        """
        return cls.detect(llm, prompt_reserve=stable_tokens, **kwargs)

    def to_dict(self) -> dict[str, Any]:
        return {
            "window": self.window,
            "output_reserve": self.output_reserve,
            "tool_schema_reserve": self.tool_schema_reserve,
            "prompt_reserve": self.prompt_reserve,
            "utilization": self.utilization,
            "input_ceiling": self.input_ceiling,
            "available": self.available,
            "window_source": self.window_source,
        }


# ----------------------------------------------------------------------
# RESULT OBJECTS
# ----------------------------------------------------------------------
@dataclass
class ContextSection:
    name: str
    text: str
    tokens: int
    priority: int  # higher = evicted sooner; 0 = never dropped
    position: str  # "head" | "middle" | "tail"


@dataclass
class DroppedItem:
    section: str
    # "capped"      -- a renderer's own limit omitted content (marker is in the text)
    # "trimmed"     -- budget pressure forced a smaller render
    # "dropped"     -- budget pressure removed the section entirely
    # "over_budget" -- mandatory sections alone exceed the budget
    reason: str
    tokens_removed: int
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "section": self.section,
            "reason": self.reason,
            "tokens_removed": self.tokens_removed,
            "detail": self.detail,
        }


#: What stands in for a handoff that could not be reduced and did not fit. Short
#: on purpose -- it goes in a window that was already too small -- and it says
#: ABSENT rather than showing nothing, because a prompt with no handoff block
#: reads exactly like a run with nothing to hand over.
_HANDOFF_DROPPED = (
    "HANDOFF: DROPPED -- the record of this run did not fit this window, so it is ABSENT, "
    "not empty. What is below is a fraction of what is known; do not report on this run, or "
    "rule anything in or out, from it alone."
)


@dataclass
class AssembledContext:
    text: str
    sections: list[ContextSection] = field(default_factory=list)
    dropped: list[DroppedItem] = field(default_factory=list)
    estimated_tokens: int = 0
    budget: ContextBudget = field(default_factory=ContextBudget)
    over_budget: bool = False

    def __str__(self) -> str:  # so callers can still drop it straight into a prompt
        return self.text

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "sections": [
                {"name": s.name, "tokens": s.tokens, "position": s.position} for s in self.sections
            ],
            "dropped": [d.to_dict() for d in self.dropped],
            "estimated_tokens": self.estimated_tokens,
            "budget": self.budget.to_dict(),
            "over_budget": self.over_budget,
        }


# ----------------------------------------------------------------------
# SMALL PURE HELPERS
# ----------------------------------------------------------------------
def _clip(text: str, limit: int) -> str:
    """Clip with a stated omission count. Never a bare slice."""
    text = str(text)
    if len(text) <= limit:
        return text
    return f"{text[:limit]}...[+{len(text) - limit} chars]"


def _first_sentence(text: Any, limit: int = 160) -> str:
    flat = " ".join(str(text or "").split())
    if not flat:
        return ""
    return _clip(flat.split(". ")[0], limit)


def _is_finding_turn(turn: dict[str, Any]) -> bool:
    """A history turn that IS a finding. These are evidence, never paraphrased."""
    if turn.get("role") == "finding":
        return True
    if "metricImpact" in turn:
        return True
    return str(turn.get("id", "")).startswith("find-")


def _finding_verbatim(row: dict[str, Any]) -> str:
    """Reproduce a finding row without reformatting any of its numbers.

    No format specs: '{:.2f}' on 0.9 prints 0.90, which is a number the store
    never held. Verbatim means verbatim.
    """
    parts = [f"- [{row.get('id', 'no-id')}] {row.get('title', '')}"]
    description = str(row.get("description") or row.get("content") or "").strip()
    if description:
        parts.append(f"  {description}")
    tail = []
    if row.get("metricImpact") is not None:
        tail.append(f"impact: {row['metricImpact']}")
    if row.get("confidence") is not None:
        tail.append(f"confidence: {row['confidence']}")
    if row.get("columnRef"):
        tail.append(f"column: {row['columnRef']}")
    if tail:
        parts.append("  " + " | ".join(tail))
    return "\n".join(parts)


def _model_narrative(llm: Any, ask: str, material: str) -> Optional[str]:
    """Optional model-written narrative, always labelled, always additive.

    Returns None on every failure path (no model, mock model, provider error,
    empty answer) so the caller keeps the deterministic extract unchanged.
    """
    if llm is None:
        return None
    # The mock emits self-identifying placeholder text. Labelling that as a
    # model summary would present a canned string as analysis.
    if "mock" in str(getattr(llm, "_llm_type", "")).lower():
        return None
    try:
        raw = llm.invoke(f"{ask}\n\n{material}")
        text = str(getattr(raw, "content", raw)).strip()
    except Exception:
        return None
    if not text or text.startswith("[MOCK"):
        return None

    label = getattr(llm, "model_name", None) or getattr(llm, "model", None)
    if not label:
        try:
            from app.engines.llm_factory import describe_active_model

            active = describe_active_model()
            label = f"{active.get('provider')}/{active.get('model')}"
        except Exception:
            label = "unidentified model"
    return (
        f"--- MODEL-GENERATED NARRATIVE ({label}) -- interpretation only; "
        "the rows above are the measured record ---\n" + text
    )


# ----------------------------------------------------------------------
# SECTION RENDERERS (pure, no LLM)
# ----------------------------------------------------------------------
def render_objective(objective: str, constraints: dict[str, Any]) -> str:
    constraints = constraints or {}
    return (
        "=== OBJECTIVE & BOUNDS ===\n"
        f"GOAL: {objective}\n"
        f"CONSTRAINTS: RAM <= {constraints.get('maxRamMb', 1024)} MB | "
        f"Time <= {constraints.get('maxTimeMin', 10)} min | "
        f"Hardware: {constraints.get('hardware', 'CPU Only')}"
    )


# ----------------------------------------------------------------------
# ORDERING THE ROWS IN TIME
# ----------------------------------------------------------------------
# One detector, shared. The chat route had a 19-word English column-name regex
# (`date|time|month|quarter|...`) deciding whether a whole class of question was
# answerable. It refused a column of `Jan 2024`...`Dec 2024` called
# `when_it_happened` — twelve ordered months — and the refusal then asserted, as
# fact, that "every column is a single static snapshot per row", a claim about
# the user's data that nothing had measured. The name list also fails on
# `fecha`, on a Japanese header, and on anything a profiler typed as text.
#
# So: PARSE THE VALUES. The profile already carries `sampleValues`, and pandas
# — already a dependency, and the thing that read the file in the first place —
# already knows every date grammar this would otherwise enumerate by hand,
# including `2024Q1` and `Jan 2024`.
@dataclass(frozen=True)
class OrderColumn:
    """A column that could put this dataset in order, and how we know."""

    name: str
    #: "declared by the profiler" | "parsed from the values"
    basis: str
    #: Share of the sampled values that parsed as a point in time, 0..1.
    coverage: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "basis": self.basis, "coverage": round(self.coverage, 3)}

    def __str__(self) -> str:
        pct = f"{self.coverage:.0%} of sampled values parse as a date/period"
        return f"{self.name} ({self.basis}" + (f"; {pct}" if self.coverage else "") + ")"


#: The canonical order-column detector lives in `data_engine` (it takes a
#: DataFrame; `model_engine`'s splitter and the three time-series modules use
#: it). This module answers the same question about a PROFILE, because the chat
#: route holds no DataFrame — it has column names, dtypes and `sampleValues`,
#: and loading the file to answer "can this be forecast" would be a file read on
#: every turn. Both must agree, so the value-level parse is delegated whenever
#: `data_engine` exposes one: ONE call site, one line to swap.
#: The canonical detector landed as `data_engine.order_kind(series) -> dict|None`
#: carrying a measured `coverage`. The older spellings stay in the tuple so this
#: keeps working either way — what matters is that ONE parser decides, not which
#: name it arrived under.
_DELEGATES = ("order_kind", "time_coverage", "parse_time_values")


#: Below this the canonical detector declines to answer at all (`len(vals) < 3`),
#: because "is this column an ordering axis" needs enough of the column to see an
#: order. A profile's `sampleValues` is often two or three values, and asking a
#: question the detector cannot answer and reading its refusal as "no" is how a
#: real date column came back as not-a-clock.
_DELEGATE_MIN_SAMPLES = 3


def _delegated_coverage(samples: list[str], column: str = "") -> Optional[float]:
    """`data_engine`'s own answer, if it publishes one AND can give one.

    ``column`` is the name the samples came from, carried for one reason: the
    delegate refuses an implausible parse by NAME (`data_engine._earned_clock`
    reads `Series.name`), and a series built from a bare list has none -- so
    every refusal on this path printed "order: column refused as a time axis",
    attributable to nothing. `ethics.screen_columns` reaches here for every
    column of every profile, so that was most of the noise.

    Not a rival detector: the delegate answers a column-level question and this
    module's `time_coverage` is the value-level primitive underneath it. On a
    sample too small for the delegate, the primitive is the honest answer —
    which is why the fall-through below is not a second opinion.
    """
    if len(samples) < _DELEGATE_MIN_SAMPLES:
        return None
    try:
        import pandas as pd

        from app.engines import data_engine
    except Exception:  # pragma: no cover - partial app
        return None
    for name in _DELEGATES:
        fn = getattr(data_engine, name, None)
        if not callable(fn):
            continue
        try:
            if name == "order_kind":
                # A profile stores `sampleValues` as STRINGS, but the detector's
                # year / yyyymm / epoch branches key on an integer dtype — they
                # have to, because that is where the plausibility ranges live
                # that stop a row id being read as nanoseconds. Handing it the
                # raw strings meant `fy = ["2019","2020"]` never reached the
                # year branch at all. So give it what a real frame would: the
                # numeric dtype when every sample is numeric, text otherwise.
                series = pd.Series(samples, name=column or None)
                numeric = pd.to_numeric(series, errors="coerce")
                out = fn(numeric if numeric.notna().all() else series)
            else:
                out = fn(samples)
        except Exception:  # pragma: no cover - a detector that raises
            return None
        if out is None:
            # It looked and found no time axis. That is an answer — 0.0 — not a
            # reason to fall through to a second opinion.
            return 0.0
        if isinstance(out, dict):
            return float(out.get("coverage") or 0.0)
        try:
            return float(out)
        except (TypeError, ValueError):  # pragma: no cover - unexpected shape
            return None
    return None


def time_coverage(values: Any, column: str = "") -> float:
    """Fraction of these values that parse as a point in time. 0.0 when none do.

    Structural, not lexical: it asks the parser, so `2024-03-15`, `2024Q1`,
    `Jan 2024`, `15/03/2024` and `2024` all answer for themselves, and `starter`,
    `123.45`, `+1 415 555 0132` and `123-45-6789` all decline.
    """
    samples = [str(v).strip() for v in (values or []) if str(v).strip() not in ("", "null", "None", "nan")]
    if not samples:
        return 0.0
    delegated = _delegated_coverage(samples, column)
    if delegated is not None:
        return delegated
    try:
        import warnings

        import pandas as pd

        with warnings.catch_warnings():
            # A column of mixed junk warns about inferred formats on every call.
            warnings.simplefilter("ignore")
            parsed = pd.to_datetime(pd.Series(samples), errors="coerce")
        return float(parsed.notna().mean())
    except Exception:  # pragma: no cover - pandas absent or a pathological input
        return 0.0


def order_columns(profile: Optional[dict[str, Any]]) -> list[OrderColumn]:
    """Columns that could order this dataset in time, measured from the data.

    Two ways a column qualifies, in this order:

      1. the PROFILER typed it as a date or a time — it read the whole file, so
         its answer beats any sniff of ten sampled values;
      2. `data_engine.order_key` — THE canonical primitive — makes a sortable
         time key out of its sampled values.

    The second route used to be a local `pd.to_datetime` coverage check plus an
    id-guard of its own: "values made only of digits parse as years, so they
    count only when the column does not have a distinct value for every row".
    That guard stripped `-` and `+` before `isdigit()`, which makes `2024-01-01`
    and `2024-01` all-digits — and a real time series normally DOES have one row
    per date. So an ISO-dated column the profiler happened to type as text, and
    a `202401` yyyymm key, were both thrown away as identifiers, and whether a
    date was detected depended on its separator.

    `data_engine.order_key` already carries the plausibility ranges that guard
    said it existed to provide (1800..2200 for a year, 180001..220012 for a
    yyyymm, two epoch windows), and it gets all three of those columns right.
    Second-guessing the canonical detector with a weaker copy is what produced
    the false negatives; the copy is gone.

    TWO guards survive, and neither second-guesses the canonical detector:

      - a bare four-digit number is both a year and a perfectly good id, which
        is genuinely ambiguous. A year repeats across rows; an id does not.
        THIS ONE IS LOAD-BEARING, not belt-and-braces, and the paragraph above
        reads as though it were not: the canonical detector carries the RANGE
        and not the repetition. `_digit_key` returns a key for any integer in
        1800-2200; "a year repeats, an id does not" is implemented in
        `_earned_clock("year", ...)`, which `order_kind` reaches and
        `order_key` — what `_order_coverage` delegates to — does not. Executed:
        `order_key(pd.Series(['1841','1842','1843','1844']))` returns a key.
        So deleting this as redundant offers a four-digit id as a clock on any
        profile without a `distinctCount`.
      - `ORDER_MIN_DISTINCT`, which is the canonical detector's OWN floor,
        imported rather than restated. Without it this function said yes to a
        constant date column that `order_kind` says no to, and the two answers
        reach the same chat turn.
    """
    return _order_verdicts(profile)[0]


def _order_verdicts(
    profile: Optional[dict[str, Any]],
) -> tuple[list[OrderColumn], list[tuple[int, str]]]:
    """ONE pass, two views: the columns that qualified, and why the rest did not.

    This is `order_columns`' whole body — see its docstring, which is the
    specification for everything below. It is factored out for one reason: the
    reasons were computed here and thrown away, so the sentence the USER reads
    when nothing qualifies (`no_time_dimension_brief`) had to describe the
    outcome without them, and it described it WRONGLY.

    MEASURED, on the largest profile in the store (138,236 rows x 21 columns):
    `year` holds `2023` in every row and `card_bin` holds `4802`. Both parse as
    dates perfectly well; one is refused by `ORDER_MIN_DISTINCT` and the other
    by the 1800-2200 window. The brief told the user "none of the sampled
    values parse as a date or a period", which is false about both — so a user
    whose clock was declined by a GUARD was told their file has nothing
    date-shaped in it, and had nothing to push back on.

    The declined list is `(rank, sentence)`; rank 0 is a plausible clock a
    guard turned down and rank 1 is a column that never looked like one, so a
    caller that can only afford a few names shows the ones worth disputing.
    Nothing here re-detects anything: every sentence is built from a number
    this function already had in its hand.
    """
    from app.engines.data_engine import ORDER_MIN_DISTINCT

    rows = (profile or {}).get("rowCount")
    out: list[OrderColumn] = []
    declined: list[tuple[int, str]] = []
    for col in (profile or {}).get("columns") or []:
        if not isinstance(col, dict):
            continue
        name = str(col.get("name") or "")
        if not name:
            continue
        # The canonical detector's own floor (`data_engine.ORDER_MIN_DISTINCT`,
        # applied in `order_kind`), applied here too so the answer the refusal
        # gate reads cannot contradict the answer measured from the file. A
        # daily extract whose `report_date` holds one value for all 200 rows was
        # typed `date` by the profiler and offered here as an order column,
        # while `order_kind` rejected it — so the prompt said CROSS_SECTIONAL
        # and the route staged a forecast on the same turn.
        # `distinctCount` is the profiler's whole-file count; when it is absent
        # nothing has been measured and the column is judged on its values as
        # before, because "unknown" is not "one" (house rule 5).
        distinct = col.get("distinctCount")
        if isinstance(distinct, int) and distinct < ORDER_MIN_DISTINCT:
            over = f" in {rows:,} rows" if isinstance(rows, int) else ""
            declined.append((0, f"{name} holds {distinct} distinct value(s){over}, "
                                "so it puts no row before another"))
            continue
        dtype = str(col.get("type") or col.get("dtype") or "").lower()
        if "date" in dtype or "time" in dtype:
            out.append(OrderColumn(name, "declared by the profiler", 1.0))
            continue
        samples = [str(v).strip() for v in (col.get("sampleValues") or []) if str(v).strip()]
        if not samples:
            continue
        coverage = _order_coverage(samples, name)
        if coverage < 1.0:
            # Every sampled value, or it is not an axis: one date in a column of
            # free text orders nothing, and a partial match is how a "possible"
            # becomes a promise.
            #
            # SAID AS WHAT THE DETECTOR DID, NOT AS WHAT THE VALUES ARE. A
            # bank identification number parses as a date and is then refused
            # for landing outside the calendar, so "these do not parse" is a
            # claim this function has not measured and, on the corpus's largest
            # file, is simply untrue. "Gave no usable time key" is the thing
            # `_order_coverage` actually returned.
            if coverage:
                declined.append((0, f"{name}: only {coverage:.0%} of its sampled "
                                    "values gave a usable time key"))
            else:
                declined.append((1, f"{name}: its sampled values "
                                    f"({', '.join(samples[:2])}) gave no usable time key"))
            continue
        if all(len(s) == 4 and s.isdigit() for s in samples):
            distinct, count = col.get("distinctCount"), rows
            if isinstance(distinct, int) and isinstance(count, int) and count and distinct >= count:
                # unique per row: an identifier, not a clock
                declined.append((0, f"{name}: four digits, and {distinct} distinct "
                                    f"values in {count:,} rows — one per row makes it "
                                    "an identifier, not a clock"))
                continue
        out.append(OrderColumn(name, "parsed from the values", coverage))
    return out, declined


def _order_coverage(samples: list[str], name: str = "") -> float:
    """How much of a sample the CANONICAL detector can order in time.

    Delegates to `data_engine.order_key`, which handles integer calendar codes
    (`202401`), period labels (`2024-01`, `2024 Q3`) and parsed dates behind one
    contract. Falls back to the local date sniff only when pandas or the data
    engine is unavailable, which is the only thing the local copy was ever
    needed for.

    ``name`` is the COLUMN the samples came from, and it is passed for one
    reason: `order_key` refuses implausible parses through `_earned_clock`,
    which names the column in its refusal by reading `Series.name`. This
    function used to build the series out of a bare list, so every refusal on
    this path read "order: column refused as a time axis" -- `img_width`'s
    sampled '1135' printed exactly that, once per prompt render, with nothing
    to attribute it to. It is not the detector's job to guess the name; it is
    the caller's to carry it.
    """
    try:
        import pandas as pd

        from app.engines.data_engine import order_key

        key = order_key(pd.Series(samples, name=name or None))
        return 0.0 if key is None else float(pd.Series(key).notna().mean())
    except Exception:  # pragma: no cover - pandas absent or a pathological input
        return time_coverage(samples, name)


def render_dataset(
    profile: Optional[dict[str, Any]],
    max_columns: int = 20,
    *,
    nature: Any = None,
) -> str:
    """Schema summary only. previewRows are deliberately never inlined.

    A PURE FORMATTER. It reads the profile dict it is handed and touches no
    file, because every caller is on the asyncio event loop: `api/projects.py`
    calls it inside `async def chat` before its first `await`, and
    `build_context` calls it up to four more times while it fits the window.

    It briefly derived the nature itself, from `profile['filePath']`, and that
    put the whole of `dataset_nature.describe` - a sha256, a 200k-row sample
    read, a whole-file profile, an order detection and a leakage screen - on the
    loop: 48.32s measured on a 12.6 MB CSV, on the first turn per file version,
    per process. That is the incident this route's own comment records
    (`/health` 0.22s -> 14.56s), with the stall an order of magnitude bigger.

    So `nature` is supplied BY THE CALLER or it is not rendered at all. A caller
    that wants the block computes it off the loop:

        nature = await asyncio.to_thread(dataset_nature.describe_quietly, path)
    """
    if not profile:
        return ""
    columns = profile.get("columns") or []
    shown = columns[: max(0, max_columns)]
    lines = [
        "=== DATASET (reference only -- no rows inlined) ===",
        f"File: {profile.get('fileName')}",
    ]
    if profile.get("filePath"):
        lines.append(f"Path: {profile['filePath']}")
    rows = profile.get("rowCount")
    lines.append(
        f"Shape: {format(rows, ',') if isinstance(rows, int) else 'unknown'} rows x "
        f"{profile.get('columnCount', len(columns))} columns"
    )
    # ONE target line. It shipped twice - here from the stored profile blob, and
    # again six lines down from the nature, which re-profiles from DISK. Same
    # question, two answers, and after a file is replaced in place they are
    # answers about different bytes with nothing to say which is current. The
    # nature's is preferred when there is one: it carries the WHY (an outcome
    # keyword, or the profiler's positional fallback) and it describes the bytes
    # on disk now.
    if nature is not None and nature.was_read:
        lines.append(f"Target candidate: {nature.target_reason}")
    else:
        lines.append(f"Target candidate: {profile.get('targetCandidate') or 'none detected'}")
    if shown:
        lines.append(
            "Columns: " + ", ".join(f"{c.get('name')} ({c.get('type')})" for c in shown)
        )
    # MEASURED, and stated either way. Withholding this is what let a refusal
    # invent a reason: the composer was handed names and dtypes only, so when
    # the harness told it there was no time column it had no way to notice that
    # `when_it_happened` held twelve ordered months.
    #
    # ALWAYS RENDERED, even beside a nature that answers the same question from
    # the file. This is the answer the harness ACTS on - api/projects.py's
    # no-time-dimension refusal and affordances.py both gate on
    # `order_columns(profile)` - and suppressing it did not leave one answer in
    # the prompt, it left the answer nobody acts on. A single-date daily extract
    # then printed "CROSS_SECTIONAL - no column orders these rows" while the
    # route staged a forecast plan off the very same turn.
    ordering = order_columns(profile)
    if ordering:
        # SCOPE, SAID WHERE THE COLUMN IS NAMED.
        #
        # This line answers "do these values parse as a point in time". It does
        # NOT answer "is this column the clock these rows run on" - that is the
        # ownership test in `data_engine.order_column`, it needs the FRAME, and
        # no caller of this pure formatter holds one (see the 48.32s incident in
        # the docstring above for why it will not be given one).
        #
        # MEASURED, BLADE `soccer`: 146,028 player-referee dyads whose only date
        # is `birthday`. The profiler types it `datetime`, so it is named here;
        # `order_column` refuses it as an ATTRIBUTE of `playerShort` and
        # `dataset_nature` reports CROSS_SECTIONAL. The NOTE below reconciles
        # the two - but ONLY when a caller supplies a nature, and the two
        # production callers (`api/projects.py` chat and `build_context` above)
        # both call `render_dataset(profile)` with none. So the prompt named
        # `birthday` as this dataset's time axis, unqualified, in the same turn
        # the agent loop had already been told CROSS_SECTIONAL by `load_data`.
        #
        # The fix is not a second ownership test here - that is the drift class
        # this codebase keeps meeting. It is to stop the line claiming more than
        # it measured, which is true whether or not a nature ever arrives.
        lines.append(
            "Time/order columns: " + "; ".join(str(o) for o in ordering)
            + " — PARSED from sampled values. A date can be an attribute of an entity "
            "(a birthday, one per player) and not this dataset's clock; only "
            "data_engine.order_column decides that, from the whole file. Where the "
            "ordering block below carries its verdict, that is the one measured on the "
            "file; where there is no such block, this line has not been checked against it."
        )
    else:
        lines.append(
            "Time/order columns: none — no column is typed as a date and no column's "
            "sampled values parse as dates or periods. That is what was checked; it "
            "is not a claim about anything else in these rows."
        )
    if nature is not None:
        # Carried even when UNREAD: "the file could not be read" is a different
        # thing to say than "these rows are cross-sectional", and the model has
        # to be able to tell them apart (house rule 5).
        lines.append(nature.as_prompt_block())
        # The two detectors read different inputs - sampled profile values here,
        # the whole file there - so they can differ, and a disagreement the model
        # is left to notice for itself is worse than either answer. Say it, and
        # say which one the harness will act on.
        if nature.was_read and bool(ordering) != nature.is_temporal:
            lines.append(
                "NOTE - these two disagree: the profile's sampled values say "
                + (f"'{ordering[0].name}' can order these rows" if ordering
                   else "no column can order these rows")
                + ", the file itself says the opposite (above). The refusal gate and the "
                "tool-affordance list act on the profile's answer, so a temporal request "
                "will be "
                + ("allowed through" if ordering else "refused")
                + " on this turn regardless of what the file says."
            )
    omitted = len(columns) - len(shown)
    if omitted > 0:
        lines.append(
            f"[{omitted} of {len(columns)} columns omitted -- full schema in the dataset profile]"
        )
    return "\n".join(lines)


def no_time_dimension_brief(profile: Optional[dict[str, Any]]) -> str:
    """What to tell the composer when a time question meets timeless data.

    Reports what was CHECKED. The sentence this replaces asserted what was true
    — "every column is a single snapshot per row" — about data the harness had
    not looked at, and the model repeated it to the user as a finding about
    their file.

    AND THEN IT DID THE SAME THING ABOUT DATA THE HARNESS HAD LOOKED AT. It
    said "none of the sampled values parse as a date or a period", which is a
    fact about the VALUES; what the harness measured is a fact about the
    DETECTOR, and the two part company exactly where the guards live. MEASURED
    on the corpus's largest stored profile (138,236 rows): `2023` and `4802`
    both parse, and were refused by `ORDER_MIN_DISTINCT` and by the 1800-2200
    window respectively. The user was told their file had nothing date-shaped
    in it.

    So the declined candidates are NAMED, with the number that disqualified
    each. That is the "name why" half of refuse-and-name, and it is the half a
    user can answer: a person who can read "`year` holds 1 distinct value in
    138,236 rows" can say "right, it is all one year, give me the within-year
    shape instead", which is a conversation the old sentence made impossible.

    COST: one extra `_order_verdicts` pass over the SAMPLED values, on the one
    turn where the harness refuses and files no plan. Not a file read — the
    48.32s stall this module records came from re-profiling from DISK, and
    nothing here touches the disk.

    ponytail: three names, ranked, not all of them. A 21-column file declines
    21 columns and this brief is per-turn context paid against the observation
    budget; rank 0 (a plausible clock a guard turned down) is what a user would
    dispute. Upgrade path: let the caller pass the cap if a surface ever wants
    the full list.
    """
    name = (profile or {}).get("fileName") or "this dataset"
    columns = [str(c.get("name")) for c in (profile or {}).get("columns") or [] if isinstance(c, dict)]
    declined = [s for _, s in sorted(_order_verdicts(profile)[1], key=lambda d: d[0])]
    why = ""
    if declined:
        more = len(declined) - 3
        why = ("The nearest candidates and what disqualified each: "
               + "; ".join(declined[:3])
               + (f" (and {more} more column(s))" if more > 0 else "") + ". ")
    return (
        f"you checked every column in {name} for a time axis and none qualified "
        f"({len(columns)} column(s) checked): none is typed as a date or a time "
        f"by the profiler, and none passed the ordering check. {why}So a forecast, "
        "trend or before/after comparison cannot be ordered, and no plan was "
        "filed. Say exactly that — what was checked, not what their rows are — "
        "NAME the declined column(s) and the measurement that declined each, so "
        "they can tell you if one is wrong, then say what WOULD make it "
        "answerable (a dated file, or this same table with a period column) and "
        "offer what this data can answer."
    )


def render_findings(findings: list[dict[str, Any]], limit: int = 6) -> str:
    """Findings as identifiers + measured impact. Full text lives in the store."""
    findings = findings or []
    if not findings:
        return ""
    shown = findings[-limit:] if limit > 0 else []
    lines = [
        f"=== VERIFIED FINDINGS ({len(shown)} of {len(findings)} shown; full text in the store) ==="
    ]
    for f in shown:
        bits = [f"- [{f.get('id', 'no-id')}] {f.get('title', '')}"]
        if f.get("metricImpact") is not None:
            bits.append(f"impact: {f['metricImpact']}")
        if f.get("confidence") is not None:
            bits.append(f"confidence: {f['confidence']}")
        lines.append(" | ".join(bits))
    omitted = len(findings) - len(shown)
    if omitted > 0:
        lines.append(
            f"[{omitted} older findings omitted from this context -- retrieve by id from the store]"
        )
    return "\n".join(lines)


#: How much of a finding's own text the chat context carries. A finding's
#: `description` IS the answer — the reversal, the adjusted effect, the
#: mechanism — and the chat route used to pass the title alone.
FINDING_BODY_CHARS = 700


def render_finding(finding: dict[str, Any], body_chars: int = FINDING_BODY_CHARS) -> str:
    """One finding, with the thing that makes it worth having.

    The chat route rendered findings as ``f"{title}  [{id}]"``. Measured live:
    an agent run found a genuine Simpson's reversal — crude OR 0.8936, adjusted
    OR 1.1111, labelled a reversal in the finding's own first paragraph — and
    the reply to "whats the result" was "Your hunch is right on the money.
    Higher ticket volume reliably predicts churn." The single most valuable
    thing the harness produced was not in the composer's context at all, so it
    could not be in the answer, and the user was left with the naive story the
    analysis had just overturned.

    So a finding renders as what was adjudicated (`verdict`, which is the same
    sentence `adjudicate.Adjudication.headline()` builds), what was measured
    (`metricImpact`), how much of it survived the gate (`confidence`), and the
    opening of the finding's own text. Truncation is labelled: a half-answer
    that hides its own edge is how "describe the 5th idea" invented one.
    """
    if not isinstance(finding, dict):
        return ""
    fid = finding.get("id") or "no-id"
    lines = [f"{finding.get('title') or 'untitled finding'}  [{fid}]"]

    verdicts = []
    for entry in finding.get("preRegistration") or []:
        verdict = (entry.get("verdict") or {}) if isinstance(entry, dict) else {}
        standing = verdict.get("verdict") or verdict.get("standing_verdict")
        if not standing:
            continue
        hyp = verdict.get("hypothesis") or {}
        controls = hyp.get("controls") or []
        verdicts.append(
            f"{str(standing).replace('_', ' ').upper()}: "
            f"{hyp.get('feature') or 'feature'} -> {hyp.get('target') or 'target'}"
            + (f" (adjusted for {', '.join(controls)})" if controls else "")
        )
    if verdicts:
        lines.append("    adjudicated: " + "; ".join(verdicts[:3]))
    if finding.get("metricImpact"):
        lines.append(f"    measured: {finding['metricImpact']}")
    if finding.get("confidence") is not None:
        lines.append(f"    gate confidence: {finding['confidence']}")

    body = " ".join(str(finding.get("description") or "").split())
    if body:
        shown = body[:body_chars]
        dropped = len(body) - len(shown)
        lines.append(
            f"    what it said: {shown}"
            + (f" […{dropped} more characters; ask for the full finding]" if dropped else "")
        )
    return "\n".join(lines)


def render_ruled_out(hypotheses: list[dict[str, Any]], limit: int = 6) -> str:
    tested = [
        h for h in (hypotheses or [])
        # 'not_supported' = raw-significant but withdrawn by multiplicity
        # correction. Omitting it here hid a tested hypothesis from the
        # ALREADY-TESTED block, so the agent could re-propose what it just ruled out.
        if h.get("status") in ("supported", "refuted", "inconclusive", "not_supported")
    ]
    if not tested:
        return ""
    shown = tested[-limit:] if limit > 0 else []
    lines = [f"=== ALREADY TESTED ({len(shown)} of {len(tested)} shown -- do not repeat) ==="]
    for h in shown:
        line = f"- [{str(h.get('status', '')).upper()}] {h.get('statement', '')}"
        evidence = (h.get("evidence") or {}).get("summary")
        if evidence:
            line += f" ({evidence})"
        lines.append(line)
    omitted = len(tested) - len(shown)
    if omitted > 0:
        lines.append(f"[{omitted} earlier tested hypotheses omitted -- retained in the store]")
    return "\n".join(lines)


def render_active_hypothesis(active: Optional[dict[str, Any]]) -> str:
    if not active:
        return ""
    return (
        "=== CURRENT HYPOTHESIS UNDER TEST ===\n"
        f"[{active.get('id', 'no-id')}] {active.get('statement', '')}\n"
        f"Rationale: {active.get('rationale', '')}"
    )


def render_observation(
    observation: Optional[str],
    artifact_path: Optional[str] = None,
    head_lines: int = 12,
    tail_lines: int = 8,
) -> str:
    """Head + parsed result block + tail + an explicit truncation marker.

    The parsed <<<LABRYNN_RESULT>>> block IS the compact form of the run, so it
    is always kept whole: dropping it turns every finding "inconclusive".
    """
    if not observation:
        return ""
    lines = observation.splitlines()
    total = len(lines)

    # Imported here, not at module scope: keeps this module out of the pandas
    # import chain and immune to an import cycle if investigation.py grows one.
    try:
        from app.engines.investigation import InvestigationEngine

        result = InvestigationEngine.parse_result_block(observation)
    except Exception:
        result = None

    body: list[str] = ["=== LATEST OBSERVATION ==="]
    if total <= head_lines + tail_lines:
        body.extend(_clip(ln, _MAX_LINE_CHARS) for ln in lines)
    else:
        body.extend(_clip(ln, _MAX_LINE_CHARS) for ln in lines[:head_lines])
        omitted = total - head_lines - tail_lines
        body.append(
            f"[truncated: {format(omitted, ',')} of {format(total, ',')} lines omitted -- "
            + (
                f"full output at {artifact_path}]"
                if artifact_path
                else "full output NOT persisted to an artifact path]"
            )
        )
        if tail_lines > 0:
            body.extend(_clip(ln, _MAX_LINE_CHARS) for ln in lines[-tail_lines:])

    if result is not None:
        body.append(f"Parsed result block (verbatim from the sandbox): {result}")
    return "\n".join(body)


def render_instruction(instruction: Optional[str]) -> str:
    if not instruction:
        return ""
    return f"=== INSTRUCTION ===\n{instruction}"


# ----------------------------------------------------------------------
# COMPACTION
# ----------------------------------------------------------------------
def compact_history(
    history: Optional[list[dict[str, Any]]],
    keep_recent: int = 3,
    llm: Any = None,
) -> str:
    """Compact older turns; keep findings verbatim and recent turns verbatim.

    Tier 1 (deterministic, always): older conversational turns collapse to one
    extracted sentence each. Findings are held out of that entirely -- they are
    the evidence, and a paraphrased statistic is a fabricated statistic.
    Tier 2 (only with a real model): an appended, labelled narrative. Additive.
    """
    history = history or []
    if not history:
        return ""

    finding_turns = [t for t in history if _is_finding_turn(t)]
    turns = [t for t in history if not _is_finding_turn(t)]
    keep_recent = max(0, keep_recent)
    recent = turns[-keep_recent:] if keep_recent else []
    older = turns[: len(turns) - len(recent)]

    lines = [
        f"=== HISTORY ({len(older)} of {len(turns)} turns compacted; "
        "deterministic extract, no model summarization) ==="
    ]
    if older:
        roles: dict[str, int] = {}
        for t in older:
            role = str(t.get("role", "unknown"))
            roles[role] = roles.get(role, 0) + 1
        lines.append("compacted: " + ", ".join(f"{r} x{n}" for r, n in sorted(roles.items())))
        for t in older:
            extract = _first_sentence(t.get("content"))
            if extract:
                lines.append(f"- [{t.get('role', 'unknown')}] {extract}")

    if finding_turns:
        lines.append(f"--- FINDINGS PRESERVED VERBATIM ({len(finding_turns)}) ---")
        lines.extend(_finding_verbatim(f) for f in finding_turns)

    if recent:
        lines.append(f"--- RECENT TURNS ({len(recent)}, verbatim) ---")
        for t in recent:
            lines.append(f"[{t.get('role', 'unknown')}] {str(t.get('content', '')).strip()}")

    text = "\n".join(lines)
    narrative = _model_narrative(
        llm,
        "Summarise the session intent and the obvious next step in under 80 words. "
        "Do not restate or invent any numbers.",
        text,
    )
    return f"{text}\n{narrative}" if narrative else text


def render_run_digest(
    findings: Optional[list[dict[str, Any]]],
    hypotheses: Optional[list[dict[str, Any]]],
    steps: Optional[list[dict[str, Any]]] = None,
    llm: Any = None,
) -> str:
    """Deterministic handoff digest rendered from store rows.

    Every number in the body is copied from a row, and the header states that no
    model summarized it -- so a mock-path digest can never be presented as a
    model's analysis.
    """
    findings = findings or []
    hypotheses = hypotheses or []
    steps = steps or []

    lines = [DIGEST_HEADER, f"FINDINGS (verbatim, {len(findings)} recorded):"]
    if findings:
        lines.extend(_finding_verbatim(f) for f in findings)
    else:
        lines.append("- none recorded")

    lines.append(f"HYPOTHESES ({len(hypotheses)} recorded):")
    if hypotheses:
        for h in hypotheses:
            lines.append(
                f"- [{str(h.get('status', 'untested')).upper()}] "
                f"[{h.get('id', 'no-id')}] {h.get('statement', '')}"
            )
    else:
        lines.append("- none recorded")

    if steps:
        lines.append(f"STEPS ({len(steps)} recorded, titles only):")
        lines.extend(
            f"- [{s.get('id', 'no-id')}] {s.get('type', '')}: {s.get('title', '')}" for s in steps
        )

    text = "\n".join(lines)
    narrative = _model_narrative(
        llm,
        "Given this research record, state the session intent and next steps in under 100 words. "
        "Do not introduce any number that is not already present.",
        text,
    )
    return f"{text}\n{narrative}" if narrative else text


# ----------------------------------------------------------------------
# ASSEMBLY
# ----------------------------------------------------------------------
@dataclass
class _Candidate:
    name: str
    text: str
    tokens: int
    priority: int
    position: str
    #: Render order. Float so a section can be slotted BETWEEN two existing ones
    #: without renumbering every other.
    order: float
    shrink: Optional[Callable[[int], Optional[str]]] = None
    pointer: str = ""  # what the caller is told when the section is cut


def _shrink_by_steps(
    render: Callable[[int], str],
    steps: tuple[int, ...],
    target: int,
    counter: Optional[Callable[[str], int]],
) -> Optional[str]:
    """Try progressively smaller renders; first that fits, else the smallest."""
    smallest = None
    for size in steps:
        candidate = render(size)
        smallest = candidate
        if estimate_tokens(candidate, counter) <= target:
            return candidate
    return smallest


class ContextEngine:
    """Active context synthesis under an explicit, reported token budget."""

    # Re-exported so callers need not reach into module internals.
    estimate_tokens = staticmethod(estimate_tokens)
    compact_history = staticmethod(compact_history)
    render_run_digest = staticmethod(render_run_digest)
    render_observation = staticmethod(render_observation)

    @classmethod
    def assemble_prompt_context(
        cls,
        objective: str,
        constraints: dict[str, Any],
        dataset_profile: Optional[dict[str, Any]],
        active_hypothesis: Optional[dict[str, Any]],
        findings: list[dict[str, Any]],
        hypotheses: list[dict[str, Any]],
        recent_observation: Optional[str] = None,
        *,
        instruction: Optional[str] = None,
        handoff: Any = None,
        history: Optional[list[dict[str, Any]]] = None,
        observation_path: Optional[str] = None,
        budget: Optional[ContextBudget] = None,
        llm: Any = None,
        token_counter: Optional[Callable[[str], int]] = None,
    ) -> AssembledContext:
        """Assemble the prompt context and report every eviction it had to make.

        `handoff` is how work survives a context that was CLEARED rather than
        compacted: an `engines.handoff.Handoff` (or its rendered text) standing
        in for the transcript that no longer exists. Passing the object is
        better than passing its text, because then the eviction pass can ask it
        to re-render smaller instead of cutting it off mid-block.
        """
        budget = budget or ContextBudget.detect(llm=llm)
        counter = token_counter or detect_token_counter(llm)
        available = budget.available

        # Capability detection, not an import: `handoff` imports THIS module for
        # its token estimate and its objective renderer, so importing it here
        # would be a cycle. Asking the object what it can do is how
        # `detect_window` treats an llm two hundred lines up.
        renderer = getattr(handoff, "render", None)
        handoff_text = (
            handoff if isinstance(handoff, str)
            else renderer() if callable(renderer)
            else ""
        )

        def cand(name, text, priority, position, order, shrink=None, pointer=""):
            if not text:
                return None
            return _Candidate(
                name=name,
                text=text,
                tokens=estimate_tokens(text, counter),
                priority=priority,
                position=position,
                order=order,
                shrink=shrink,
                pointer=pointer,
            )

        # Eviction priority (higher goes first): observation tail > ruled-out >
        # history > older findings > dataset columns > the handoff, which goes
        # last because it is the only memory a cleared context has. Objective
        # and instruction are priority 0 and are never dropped.
        candidates = [
            cand("objective", render_objective(objective, constraints), 0, "head", 0),
            cand(
                # Evicted LAST of everything evictable (priority 5), and second
                # in the prompt. When a handoff is present it is not one source
                # among several — it is the only memory of the run, and the
                # blocks it would lose (the constraints, the ruled-out set) are
                # the ones a fresh agent cannot rediscover. It is capped at
                # render time rather than made priority 0 for the reason
                # `memory.default_block_budget` records: an unevictable block
                # that outgrows the window refuses every call in the workspace.
                # Capped, and then kept: the eviction loop below re-renders it
                # against the space that is left and never zeroes it -- see the
                # `c.name == "handoff"` arms there for what happens when even
                # its floor does not fit.
                "handoff",
                handoff_text,
                5,
                "head",
                1,
                shrink=(lambda t: renderer(budget_tokens=t)) if callable(renderer) else None,
                pointer=(
                    "the handoff is the whole record of this run; what it dropped, it named"
                ),
            ),
            cand(
                "dataset",
                render_dataset(dataset_profile),
                30,
                "head",
                2,
                shrink=lambda t: _shrink_by_steps(
                    lambda n: render_dataset(dataset_profile, n), (10, 5, 0), t, counter
                ),
                pointer="dataset schema available in the dataset profile",
            ),
            cand(
                "findings",
                render_findings(findings),
                40,
                "middle",
                3,
                shrink=lambda t: _shrink_by_steps(
                    lambda n: render_findings(findings, n), (4, 2, 1), t, counter
                ),
                pointer=f"{len(findings or [])} findings retained in the store, retrievable by id",
            ),
            cand(
                "history",
                compact_history(history, keep_recent=3, llm=llm) if history else "",
                50,
                "middle",
                4,
                shrink=lambda t: _shrink_by_steps(
                    lambda n: compact_history(history, keep_recent=n, llm=None), (1, 0), t, counter
                ),
                pointer=f"{len(history or [])} history turns retained by the caller",
            ),
            cand(
                "ruled_out",
                render_ruled_out(hypotheses),
                60,
                "middle",
                5,
                shrink=lambda t: _shrink_by_steps(
                    lambda n: render_ruled_out(hypotheses, n), (3, 1), t, counter
                ),
                pointer="tested hypotheses retained in the store",
            ),
            cand("active_hypothesis", render_active_hypothesis(active_hypothesis), 20, "tail", 6),
            cand(
                "observation",
                render_observation(recent_observation, observation_path),
                70,
                "tail",
                7,
                shrink=lambda t: _shrink_by_steps(
                    lambda n: render_observation(
                        recent_observation, observation_path, n, max(1, n // 2)
                    ),
                    (6, 3, 1),
                    t,
                    counter,
                ),
                pointer=(
                    f"full output at {observation_path}"
                    if observation_path
                    else "full output NOT persisted to an artifact path"
                ),
            ),
            cand("instruction", render_instruction(instruction), 0, "tail", 8),
        ]
        sections = [c for c in candidates if c is not None]

        dropped: list[DroppedItem] = []
        total = sum(c.tokens for c in sections)

        # Evict until it fits: shrink first (keeps a pointer to what was cut),
        # drop the whole section only when shrinking cannot make progress.
        for c in sorted(sections, key=lambda s: -s.priority):
            if total <= available:
                break
            if c.priority == 0:
                continue
            original = c.tokens
            target = max(0, original - (total - available))
            shrunk = c.shrink(target) if c.shrink else None
            new_tokens = estimate_tokens(shrunk, counter) if shrunk else original
            if shrunk and new_tokens < original:
                c.text, c.tokens = shrunk, new_tokens
                total -= original - new_tokens
                dropped.append(DroppedItem(c.name, "trimmed", original - new_tokens, c.pointer))
                if total <= available:
                    continue
            # Still over, even at the smallest render this section can produce.
            if c.name == "handoff" and c.shrink is not None:
                # The handoff is the only memory a cleared context has, so it is
                # never deleted quietly. It has already re-rendered as small as
                # it goes (its floor is ~350 tokens), and `Handoff.render` says
                # what happens then: the smallest render is returned anyway and
                # THE CONSUMER REPORTS THE OVERRUN. That consumer is this loop,
                # and it used to do the opposite -- zero the text, so the section
                # vanished with no marker, and `over_budget` (computed after the
                # cut) came out False. What the model got instead was
                # `render_objective`'s default bounds -- "RAM <= 1024 MB | Time
                # <= 10 min" -- reading as the user's own, with their real
                # standing constraint and the ruled-out set gone without trace.
                # Leaving it in overruns the window loudly, which the caller can
                # see and act on; cutting it drifts silently, which it cannot.
                continue
            dropped.append(DroppedItem(c.name, "dropped", c.tokens, c.pointer))
            total -= c.tokens
            c.text, c.tokens = "", 0
            if c.name == "handoff":
                # A handoff passed as a plain string has no renderer, so it
                # cannot be reduced and can only go whole. It still does not go
                # SILENTLY: `.dropped` is structured output the model never
                # reads, so the prompt itself says the record is missing.
                c.text = _HANDOFF_DROPPED
                c.tokens = estimate_tokens(c.text, counter)
                total += c.tokens

        kept = [c for c in sorted(sections, key=lambda s: s.order) if c.text]

        # Renderers cap their own output (6 findings, 12+8 observation lines) and
        # state the omission inline. Lift those markers into the structured
        # report too: a caller inspecting .dropped must see everything the text
        # admits to, or the report and the prompt disagree about what was sent.
        for c in kept:
            for line in c.text.splitlines():
                marker = line.strip()
                if (
                    marker.startswith("[")
                    and marker.endswith("]")
                    and ("omitted" in marker or "truncated" in marker)
                ):
                    dropped.append(DroppedItem(c.name, "capped", 0, marker))

        text = "\n\n".join(c.text for c in kept)
        estimated = estimate_tokens(text, counter)

        over = estimated > available
        if over:
            # Mandatory sections alone exceed the budget. Say so, rather than
            # cutting the objective and letting the caller assume it was sent.
            dropped.append(
                DroppedItem(
                    "budget",
                    "over_budget",
                    estimated - available,
                    "mandatory sections alone exceed the available budget; nothing further was cut",
                )
            )

        return AssembledContext(
            text=text,
            sections=[
                ContextSection(c.name, c.text, c.tokens, c.priority, c.position) for c in kept
            ],
            dropped=dropped,
            estimated_tokens=estimated,
            budget=budget,
            over_budget=over,
        )
