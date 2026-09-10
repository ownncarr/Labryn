"""Context assembly — what the model is allowed to remember.

The bug this replaces
---------------------
Conversation history was passed as ``m["content"][:200]`` for the last eight
messages. Two hundred characters is roughly one sentence, so an answer listing
ten ideas was cut off after the first one. Asked to "describe the 5th idea", the
model could not see item five — and produced a confident description of a
different item entirely. That is the worst failure mode this product has: not a
refusal, an invention, in a context where the user has every reason to trust it.

Truncation was not the mistake by itself. Silent truncation was. A budget will
always be exceeded eventually; what matters is that the model can tell the
difference between "this is everything" and "there was more" — and, since the
second version of this module, between a turn that was SHORTENED (a stub it can
point at) and one that was DROPPED (no trace at all). The header used to call
both "shortened", which invites the model to describe content it was never
shown.

How the budget is spent
-----------------------
Newest first, whole turns only. A turn is included verbatim or it is replaced by
a labelled placeholder saying how much was dropped — never cut mid-sentence,
because a half-list reads exactly like a complete one.

    1. durable blocks     what the user has told us, the dataset profile,
                          established findings, what is already ruled out. They
                          are what the conversation is about, so they are capped
                          FIRST and the transcript takes what is left — they were
                          previously the first thing eviction reached, and then,
                          over-correcting, exempt from the budget entirely.
    2. recent turns       verbatim, walking backwards until the budget is spent.
    3. older turns        one line each: role, opening, and what was omitted.

Deterministic
-------------
No model is consulted to decide what matters. Recency is a defensible ordering
that cannot itself hallucinate, and a summariser in this position would be able
to drop the one line the next question depends on.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

from app.engines.llm.budget import estimate_tokens

logger = logging.getLogger("labrynn.context")


#: Modules whose fixed prompt shares the window with whatever this file
#: assembles. Not a list of English and not a policy — it is the set of callers
#: that pay a system prompt out of the same window, and each one MEASURES its own
#: cost (`prompt_overhead_tokens`) rather than declaring a number here.
#:
#: This exists because the two budgets used to be derived independently: the
#: transcript was allowed 25,500 tokens while `understand()` capped the whole
#: call at 27,200 and then had to carry 1,952 tokens of system text and JSON
#: schema. The gap was 1,700. Once a transcript filled, understanding was
#: refused arithmetically on every turn, forever, and every gate that reads it
#: defaulted to the permissive value.
CONSUMERS = ("app.engines.understanding", "app.engines.converse")


def consumer_reserve_tokens() -> int:
    """The largest fixed prompt any consumer of this context must ALSO fit.

    Measured from the consumers' own prompts at call time, so editing a system
    prompt or a schema cannot silently reopen the collision.
    """
    import importlib

    reserve = 0
    for name in CONSUMERS:
        try:
            reserve = max(reserve, int(importlib.import_module(name).prompt_overhead_tokens()))
        except Exception:  # pragma: no cover - a consumer that cannot be measured
            logger.debug("Could not measure the fixed prompt of %s.", name)
    return reserve


def default_budget_tokens(reserve_tokens: Optional[int] = None) -> int:
    """Tokens this context may occupy, asked rather than assumed.

    Was a flat 12,000 — a number that is wrong for every model whose window is
    not 12,000 — and then `ContextBudget.detect().available`, which was right
    about the window and blind to the caller. It is now what is left of
    `available` AFTER the caller's fixed prompt, so the assembled context and
    the prompt that carries it cannot add up to more than the window has.
    """
    try:
        from app.engines.context_engine import ContextBudget

        reserve = consumer_reserve_tokens() if reserve_tokens is None else int(reserve_tokens)
        return max(1_000, ContextBudget.for_prompt(reserve).available)
    except Exception:  # pragma: no cover - defensive
        logger.debug("Window detection unavailable; using a conservative transcript budget.")
        return 12_000


def _must_keep(messages: list[dict[str, Any]]) -> int:
    """How many of the newest turns are kept verbatim regardless of budget.

    Derived from the roles, not from a hand-picked count: keep everything back
    to and including the most recent USER turn. A follow-up almost always refers
    to what they last asked and to the answer they got ("the 5th idea", "that
    one", "why?"), so that pair is the minimum that keeps a back-reference
    resolvable. Previously this was the literal 2, which was the same thing when
    turns alternate and wrong the moment they do not.
    """
    for offset, msg in enumerate(reversed(messages or [])):
        if str(msg.get("role") or "") == "user":
            return offset + 1
    return 1


@dataclass
class ConversationContext:
    """Everything the model may cite about this conversation."""

    transcript: list[str] = field(default_factory=list)
    dataset_summary: Optional[str] = None
    findings: list[str] = field(default_factory=list)
    plan_brief: Optional[str] = None
    #: Rendered before the transcript, and capped before it — priority, not
    #: exemption. An exempt block is an unbounded one, and an unbounded block
    #: eventually refuses the whole call.
    memory_block: Optional[str] = None
    refuted_findings: list[str] = field(default_factory=list)
    ruled_out: Optional[str] = None
    open_questions: list[str] = field(default_factory=list)
    #: Findings dropped from the block for size, so the model can say so.
    findings_omitted: int = 0
    #: Durable blocks that had to be cut to fit the budget, by name. These used
    #: to be exempt from every budget ("the budget can never reach it"), which
    #: is a promise no assembler can keep: 600 recorded facts rendered a 41,213
    #: token block, the whole call was refused, and this object still reported
    #: `complete: true` because it only counted turns.
    trimmed_blocks: list[str] = field(default_factory=list)
    #: Turns replaced by a one-line stub the model can point at.
    shortened_turns: int = 0
    #: Turns with no trace in the context at all.
    dropped_turns: int = 0
    tokens_used: int = 0

    @property
    def omitted_turns(self) -> int:
        return self.shortened_turns + self.dropped_turns

    @property
    def complete(self) -> bool:
        return self.omitted_turns == 0 and not self.trimmed_blocks

    def as_blocks(self) -> list[str]:
        """The volatile prompt blocks, in the order the model should read them."""
        blocks: list[str] = []
        # First, and capped before the transcript is: this is the part that
        # made recall fail, and it is also the part that can grow forever.
        if self.memory_block:
            blocks.append(self.memory_block)
        blocks.append(
            f"ATTACHED DATASET:\n{self.dataset_summary}"
            if self.dataset_summary
            else "ATTACHED DATASET: none"
        )
        if self.findings:
            block = (
                "ESTABLISHED FINDINGS (measured here; you may cite these):\n"
                + "\n".join(f"  - {f}" for f in self.findings)
            )
            if self.findings_omitted > 0:
                block += (
                    f"\n  [{self.findings_omitted} older finding(s) not shown here — "
                    "retrieve them by id from the store rather than guessing]"
                )
            blocks.append(block)
        if self.refuted_findings:
            blocks.append(
                "FINDINGS THE USER HAS REFUTED — do not cite these as measured, "
                "and do not re-derive them without saying they were disputed:\n"
                + "\n".join(f"  - {f}" for f in self.refuted_findings)
            )
        if self.ruled_out:
            blocks.append(self.ruled_out)
        if self.open_questions:
            blocks.append(
                "STILL OPEN IN THIS INVESTIGATION:\n"
                + "\n".join(f"  - {q}" for q in self.open_questions)
            )
        if self.plan_brief:
            blocks.append(f"CURRENT PLAN:\n{self.plan_brief}")
        if self.transcript:
            header = "CONVERSATION SO FAR"
            notes = []
            if self.shortened_turns:
                notes.append(
                    f"{self.shortened_turns} older turn(s) appear as a one-line stub"
                )
            if self.dropped_turns:
                notes.append(
                    f"{self.dropped_turns} older turn(s) are NOT SHOWN AT ALL — you "
                    "have no trace of them, so say you cannot see them rather than "
                    "guessing at their content"
                )
            if notes:
                header += " (" + "; ".join(notes) + ")"
            blocks.append(header + ":\n" + "\n\n".join(self.transcript))
        return blocks

    def to_dict(self) -> dict[str, Any]:
        return {
            "turns": len(self.transcript),
            "omittedTurns": self.omitted_turns,
            "shortenedTurns": self.shortened_turns,
            "droppedTurns": self.dropped_turns,
            "tokensUsed": self.tokens_used,
            "complete": self.complete,
            "hasDataset": bool(self.dataset_summary),
            "findings": len(self.findings),
            "findingsOmitted": self.findings_omitted,
            "trimmedBlocks": list(self.trimmed_blocks),
            "refutedFindings": len(self.refuted_findings),
            "hasMemory": bool(self.memory_block),
        }


def _fit(lines: Optional[list[str]], ceiling: int) -> list[str]:
    """Newest lines that fit a token ceiling, oldest dropped first."""
    kept: list[str] = []
    spent = 0
    for line in reversed(list(lines or [])):
        cost = estimate_tokens(str(line))
        if kept and spent + cost > max(100, ceiling):
            break
        kept.append(str(line))
        spent += cost
    return list(reversed(kept))


def _clip_tokens(text: Optional[str], ceiling: int) -> tuple[Optional[str], bool]:
    """A durable block cut to a token ceiling, saying so. Never a silent slice.

    Cuts on line boundaries because every block here is a list of statements:
    half a statement reads exactly like a whole one, which is the failure this
    whole module exists to prevent.
    """
    if not text:
        return text, False
    if estimate_tokens(text) <= ceiling:
        return text, False
    source = str(text).splitlines()
    kept: list[str] = []
    spent = 0
    for line in source:
        cost = estimate_tokens(line)
        if kept and spent + cost > ceiling:
            break
        kept.append(line)
        spent += cost
    dropped = len(source) - len(kept)
    # A block that already truncated ITSELF says so on its last line, and that
    # notice is the only place the real number lives — this clip counts LINES it
    # dropped and knows nothing about the 300 facts the producer left out. Losing
    # it turned "305 of your 600 statements are not shown" into "20 lines did not
    # fit", which is how 5,000 stored facts were reported to the user as 315.
    tail = source[-1] if source and source[-1].lstrip().startswith("[") else ""
    if tail and tail not in kept:
        kept.append(tail)
    kept.append(f"  [{dropped} more line(s) here did not fit the context budget "
                "and are NOT shown — say so rather than guessing at them]")
    return chr(10).join(kept), True


def _summarise_turn(role: str, content: str, limit: int) -> str:
    """One line standing in for a turn too large to include.

    Says what was dropped. A placeholder that hides its own existence would let
    the model treat a fragment as the whole answer, which is the original bug.
    """
    opening = " ".join(content.split())[:limit]
    dropped = max(0, len(content) - len(opening))
    tail = f" […{dropped} more characters omitted from this turn]" if dropped else ""
    return f"{role}: {opening}{tail}"


#: What a turn is allowed to see. Context is SELECTED by the turn, not fixed.
#:
#: Everything used to get the same blocks — dataset profile, findings, active
#: plan — including "how was your weekend". A model handed a column list and a
#: p-value will find the data angle in any question, because that is what is in
#: front of it. The fix is not a prompt rule telling it to ignore what it was
#: just given; it is not giving it.
#:
#: "conversation" keeps the durable memory of the PERSON while dropping the work
#: context: who they are does not stop being relevant when the topic is not the
#: dataset, but the column list does.
SCOPES = ("full", "conversation")


def build(
    messages: list[dict[str, Any]],
    *,
    dataset_summary: Optional[str] = None,
    findings: Optional[list[str]] = None,
    plan_brief: Optional[str] = None,
    memory_block: Optional[str] = None,
    refuted_findings: Optional[list[str]] = None,
    ruled_out: Optional[str] = None,
    open_questions: Optional[list[str]] = None,
    budget_tokens: Optional[int] = None,
    scope: str = "full",
) -> ConversationContext:
    """Assemble the context for one turn.

    `messages` is the transcript oldest-first, as `store.project_messages`
    returns it. The newest turns are kept whole; older ones degrade to a labelled
    single line once the budget runs out.

    `scope="conversation"` drops the work context and keeps the transcript and
    the user's own facts: the turn can still follow a back-reference ("the 5th
    idea") and still knows their standing preferences — but there is no dataset
    to be pulled back toward.
    """
    if scope not in SCOPES:
        raise ValueError(f"unknown context scope {scope!r}")
    if scope == "conversation":
        dataset_summary, findings, plan_brief = None, None, None
        refuted_findings, ruled_out, open_questions = None, None, None

    budget_tokens = budget_tokens if budget_tokens is not None else default_budget_tokens()

    # Durable blocks are charged against the SAME budget as the transcript.
    # They used to be exempt ("outside the eviction path — the budget can never
    # reach it"), which is only true until one of them is big: a fact ledger
    # with 600 entries rendered 41,213 unevictable tokens, so `"hi"` came back
    # as a budget-refusal string. Priority is unchanged — they are capped and
    # then the transcript takes what is left, so a standing preference is still
    # the last thing to go — but nothing here is unbounded any more.
    trimmed: list[str] = []

    def cap(name: str, text: Optional[str], share: int) -> Optional[str]:
        clipped, was_cut = _clip_tokens(text, max(100, budget_tokens // share))
        if was_cut:
            trimmed.append(name)
        return clipped

    ctx = ConversationContext(
        dataset_summary=cap("dataset", dataset_summary, 4),
        # Budgeted, not `[-8:]`. A count is a guess about how long a title is;
        # what bounds a block has to be its actual size.
        findings=_fit(findings, budget_tokens // 10),
        plan_brief=cap("plan", plan_brief, 10),
        memory_block=cap("memory", memory_block, 4),
        refuted_findings=_fit(refuted_findings, budget_tokens // 20),
        ruled_out=cap("ruledOut", ruled_out, 10) or None,
        open_questions=_fit(open_questions, budget_tokens // 20),
    )
    ctx.findings_omitted = len(findings or []) - len(ctx.findings)
    if len(ctx.open_questions) < len(list(open_questions or [])):
        trimmed.append("openQuestions")
    ctx.trimmed_blocks = trimmed
    if not messages:
        ctx.tokens_used = sum(estimate_tokens(b) for b in ctx.as_blocks())
        return ctx

    # What the durable blocks actually cost, subtracted rather than assumed.
    # This is the whole of the old collision: two budgets derived from one
    # window by two formulas, neither knowing what the other had already spent.
    durable = sum(estimate_tokens(b) for b in ctx.as_blocks())
    transcript_budget = max(budget_tokens // 8, budget_tokens - durable)

    # A single turn may not evict every other turn — but half the budget is
    # derived from the budget rather than being a second independent constant.
    max_single_turn = max(1, transcript_budget // 2)
    # A stub is a pointer, not a summary: an eighth of what one turn may cost.
    stub_chars = max(60, max_single_turn // 8)

    keep = _must_keep(messages)
    spent = 0
    rendered: list[str] = []  # newest first while building
    for position, msg in enumerate(reversed(messages)):
        role = str(msg.get("role") or "agent")
        content = str(msg.get("content") or "")
        if not content.strip():
            continue

        verbatim = f"{role}: {content}"
        cost = estimate_tokens(verbatim)
        must_keep = position < keep

        # An enormous single turn is summarised rather than allowed to evict
        # every other turn — except when it is the answer just given, which is
        # what a follow-up most often refers to.
        too_large = cost > max_single_turn and not must_keep

        if not too_large and (must_keep or spent + cost <= transcript_budget):
            rendered.append(verbatim)
            spent += cost
            continue

        short = _summarise_turn(role, content, stub_chars)
        short_cost = estimate_tokens(short)
        if spent + short_cost > transcript_budget and not must_keep:
            # No room even for the stub. Everything older is DROPPED — counted
            # separately, because the model can point at a stub and cannot point
            # at a turn it was never shown.
            ctx.dropped_turns += len(messages) - position
            break
        rendered.append(short)
        spent += short_cost
        ctx.shortened_turns += 1

    ctx.transcript = list(reversed(rendered))
    # Everything this context will put in a prompt, not just the transcript
    # part of it. A caller sizing its call against this number was the reason
    # the two budgets could disagree.
    ctx.tokens_used = spent + durable
    return ctx
