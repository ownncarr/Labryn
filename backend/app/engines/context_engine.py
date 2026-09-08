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
critical context at both ends, filler in the middle -- objective and dataset
first, findings / compacted history / ruled-out hypotheses in the middle, then
the active hypothesis, the latest observation, and the instruction last.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional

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
    """Capability detection: ask the model object, never its name."""
    for attr in _WINDOW_ATTRS:
        value = getattr(llm, attr, None)
        if isinstance(value, int) and value > 0:
            return value, f"llm.{attr}"
    return DEFAULT_WINDOW_TOKENS, "conservative default (model window unknown)"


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
    window: int = DEFAULT_WINDOW_TOKENS
    output_reserve: int = DEFAULT_OUTPUT_RESERVE
    tool_schema_reserve: int = 0  # tool schemas are a real line item, not zero by nature
    utilization: float = DEFAULT_UTILIZATION
    window_source: str = "default"

    @property
    def available(self) -> int:
        usable = self.window - self.output_reserve - self.tool_schema_reserve
        return max(0, int(usable * self.utilization))

    @classmethod
    def detect(
        cls,
        llm: Any = None,
        window: Optional[int] = None,
        output_reserve: Optional[int] = None,
        tool_schema_reserve: int = 0,
        utilization: float = DEFAULT_UTILIZATION,
    ) -> "ContextBudget":
        source = "explicit"
        if window is None:
            window, source = detect_window(llm)
        return cls(
            window=window,
            output_reserve=DEFAULT_OUTPUT_RESERVE if output_reserve is None else output_reserve,
            tool_schema_reserve=tool_schema_reserve,
            utilization=utilization,
            window_source=source,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "window": self.window,
            "output_reserve": self.output_reserve,
            "tool_schema_reserve": self.tool_schema_reserve,
            "utilization": self.utilization,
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


def render_dataset(profile: Optional[dict[str, Any]], max_columns: int = 20) -> str:
    """Schema summary only. previewRows are deliberately never inlined."""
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
    lines.append(f"Target candidate: {profile.get('targetCandidate') or 'none detected'}")
    if shown:
        lines.append(
            "Columns: " + ", ".join(f"{c.get('name')} ({c.get('type')})" for c in shown)
        )
    omitted = len(columns) - len(shown)
    if omitted > 0:
        lines.append(
            f"[{omitted} of {len(columns)} columns omitted -- full schema in the dataset profile]"
        )
    return "\n".join(lines)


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


def render_ruled_out(hypotheses: list[dict[str, Any]], limit: int = 6) -> str:
    tested = [
        h for h in (hypotheses or [])
        if h.get("status") in ("supported", "refuted", "inconclusive")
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
    order: int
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
        history: Optional[list[dict[str, Any]]] = None,
        observation_path: Optional[str] = None,
        budget: Optional[ContextBudget] = None,
        llm: Any = None,
        token_counter: Optional[Callable[[str], int]] = None,
    ) -> AssembledContext:
        """Assemble the prompt context and report every eviction it had to make."""
        budget = budget or ContextBudget.detect(llm=llm)
        counter = token_counter or detect_token_counter(llm)
        available = budget.available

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
        # history > older findings > dataset columns. Objective and instruction
        # are priority 0 and are never dropped.
        candidates = [
            cand("objective", render_objective(objective, constraints), 0, "head", 0),
            cand(
                "dataset",
                render_dataset(dataset_profile),
                30,
                "head",
                1,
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
                2,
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
                3,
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
                4,
                shrink=lambda t: _shrink_by_steps(
                    lambda n: render_ruled_out(hypotheses, n), (3, 1), t, counter
                ),
                pointer="tested hypotheses retained in the store",
            ),
            cand("active_hypothesis", render_active_hypothesis(active_hypothesis), 20, "tail", 5),
            cand(
                "observation",
                render_observation(recent_observation, observation_path),
                70,
                "tail",
                6,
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
            cand("instruction", render_instruction(instruction), 0, "tail", 7),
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
                # Still over even at the smallest useful render: cut the rest.
                dropped.append(DroppedItem(c.name, "dropped", c.tokens, c.pointer))
                total -= c.tokens
                c.text, c.tokens = "", 0
            else:
                dropped.append(DroppedItem(c.name, "dropped", original, c.pointer))
                total -= original
                c.text, c.tokens = "", 0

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
