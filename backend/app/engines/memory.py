"""What the USER thinks — kept, so it survives the transcript.

The gap this closes
-------------------
Everything a person told Labrynn about themselves lived in exactly one place:
rows in `messages`. That is a window, not a memory. Measured on the running
backend: a standing preference stated at turn 2 was recalled correctly at turn 6
(a transcript lookup), and was GONE after forty exchanges — not summarised,
absent, with 74 turns silently dropped past the token budget. In a second
workspace the same user was told "nothing yet. no saved profile on file", and
offered "just say the word and I'll stick to it" — a promise the storage could
not keep, because they already had said the word, next door.

So the model's own reading of each turn is now written down. The understanding
call already reads every message; asking it to also report what was ASSERTED
costs no extra call. What comes back is stored as facts and rendered ahead of
the transcript, outside the eviction path — the budget can never reach it.

What a fact is
--------------
Whatever the user stated about their own thinking, in their words:

    preference     "always give effect sizes, never just p values"
    constraint     "we can't use the pre-2019 rows"
    hunch          "i think the march spike is seasonal"
    ruled_out      "it wasn't seasonality"
    correction     "no, that's wrong — it was a billing bug"   (may name a finding)
    open_question  "what's driving the enterprise cohort?"

The kinds are suggestions in the schema, not a closed enum enforced here: a kind
this file never anticipated is stored and rendered under its own heading rather
than being dropped or coerced. Nothing is enumerated in English; the model
reports what was asserted and the store keeps it.

Scope: one workspace
--------------------
Facts are keyed by project, because the schema has no user. There is no `users`
table, no owner column, and every table in the store cascades from `projects` —
so a fact that outlived a workspace would have nowhere to live and nothing to be
attached to. Rather than promise recall it cannot deliver, the rendered block
SAYS its own scope, so the model stops offering to remember things forever.
Making memory follow a person is a schema change (a user-scoped `facts` table),
and it is reported as one rather than faked here.
"""
from __future__ import annotations

import logging
import unicodedata
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional

from app import store

logger = logging.getLogger("labrynn.memory")

#: The socratic table is a generic per-project JSON journal keyed by `kind`; the
#: fact ledger is written into it under this key. A dedicated table would be
#: tidier, but adding one is a schema change in a file this builder does not own,
#: and the ledger needs no query beyond "the current set for this project".
STORE_KIND = "memory"

#: Suggested kinds, offered to the model in the schema and used to ORDER the
#: rendered block. Not a filter: an unlisted kind renders under its own heading.
KINDS = (
    "preference",
    "constraint",
    "correction",
    "ruled_out",
    "hunch",
    "open_question",
)

#: Unicode general categories that carry no identity: punctuation (P),
#: separators (Z) and control/format characters (C). Everything else is KEPT —
#: letters, digits, combining marks and SYMBOLS, which is what makes an emoji a
#: character rather than nothing.
#:
#: This was `re.compile(r"[^a-z0-9 ]+")`, which deletes every character that is
#: not ASCII. A statement written wholly in Devanagari, Cyrillic, Arabic,
#: Chinese, Japanese, Korean, Greek, Hebrew — or in emoji — normalised to the
#: EMPTY string, so every such fact of one kind collided on the key
#: `"preference::"` and `record` dropped it as "restating something already
#: held". A Hindi user could store exactly one preference per kind, for ever,
#: silently. `\w` alone is not enough either: it matches no emoji.
_DROP_CATEGORIES = frozenset("PZC")


def _key(kind: str, statement: str) -> str:
    """Identity of a fact, so restating a preference does not duplicate it.

    `casefold`, not `lower`: it is the Unicode-aware one, and it is what makes
    the German ß and the Greek final sigma compare
    equal to their other spelling instead of forking a second copy of the same
    preference. NFKC first, so a composed and a decomposed Devanagari statement
    are one statement rather than two.
    """
    text = unicodedata.normalize("NFKC", (statement or "")).casefold()
    flat = "".join(
        " " if unicodedata.category(ch)[0] in _DROP_CATEGORIES else ch
        for ch in text
    )
    return f"{(kind or '').casefold()}::{' '.join(flat.split())}"


@dataclass
class Fact:
    """One thing the user asserted, and whether it still stands."""

    id: str
    kind: str
    statement: str
    #: Id of a FINDING or an earlier FACT this one overturns. The chat route
    #: hands the model the ids it is allowed to name, so this is a reference and
    #: not a guess.
    corrects: Optional[str] = None
    source_message_id: Optional[str] = None
    stated_at: Optional[str] = None
    #: Id of the fact that replaced this one. A superseded fact is kept, never
    #: deleted: "I used to think X" is itself worth knowing, and a memory that
    #: silently rewrites its own history cannot be audited.
    superseded_by: Optional[str] = None

    @property
    def live(self) -> bool:
        return self.superseded_by is None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "statement": self.statement,
            "corrects": self.corrects,
            "sourceMessageId": self.source_message_id,
            "statedAt": self.stated_at,
            "supersededBy": self.superseded_by,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Fact":
        return cls(
            id=str(d.get("id") or f"fact-{uuid.uuid4().hex[:12]}"),
            kind=str(d.get("kind") or "note"),
            statement=str(d.get("statement") or "").strip(),
            corrects=(str(d["corrects"]) or None) if d.get("corrects") else None,
            source_message_id=d.get("sourceMessageId") or d.get("source_message_id"),
            stated_at=d.get("statedAt") or d.get("stated_at"),
            superseded_by=d.get("supersededBy") or d.get("superseded_by"),
        )


@dataclass
class Memory:
    """The fact ledger for one workspace."""

    project_id: str
    facts: list[Fact] = field(default_factory=list)

    @property
    def live(self) -> list[Fact]:
        return [f for f in self.facts if f.live and f.statement]

    def retracted(self) -> set[str]:
        """Ids the user has explicitly overturned — findings included.

        A finding the user has refuted must stop being injected as "measured;
        you may cite these". `save_finding` has no update or retract path, so
        the retraction lives here and is applied when findings are read. That is
        also the more honest shape: the refutation is a separate, dated,
        attributable statement rather than an edit that erases what was claimed.
        """
        return {f.corrects for f in self.live if f.corrects}

    def to_dict(self) -> dict[str, Any]:
        return {
            "projectId": self.project_id,
            "facts": [f.to_dict() for f in self.facts],
            "live": len(self.live),
            "retracted": sorted(x for x in self.retracted() if x),
        }


def _from_payload(project_id: str, payload: Any) -> Memory:
    """One Memory out of one stored payload. The single construction, so the
    batched reader below cannot drift from the single-project one."""
    rows = payload.get("facts") if isinstance(payload, dict) else None
    facts = [Fact.from_dict(r) for r in (rows or []) if isinstance(r, dict)]
    return Memory(project_id=project_id, facts=facts)


def load(project_id: str) -> Memory:
    return _from_payload(project_id, store.latest_socratic(project_id, STORE_KIND) or {})


def load_many(project_ids: list[str]) -> dict[str, Memory]:
    """`load` for many projects in one query.

    Exists because the retraction filter in `store.findings_for_projects` ran
    `load` once per workspace on the UI's first call: 196 reads, 4.1 s, to
    filter 199 findings.
    """
    payloads = store.latest_socratic_many(list(project_ids), STORE_KIND)
    return {pid: _from_payload(pid, payloads.get(pid) or {}) for pid in project_ids}


def record(
    project_id: str,
    reported: list[dict[str, Any]],
    *,
    source_message_id: Optional[str] = None,
    stated_at: Optional[str] = None,
) -> Memory:
    """Merge this turn's reported facts into the ledger and persist it.

    Restating something already held is not a new fact. A fact naming an id it
    `corrects` supersedes that fact if the id is one of ours, and is recorded
    against the finding otherwise.
    """
    mem = load(project_id)
    if not reported:
        return mem

    by_key = {_key(f.kind, f.statement): f for f in mem.facts}
    by_id = {f.id: f for f in mem.facts}
    added = 0
    for row in reported:
        if not isinstance(row, dict):
            continue
        statement = str(row.get("statement") or "").strip()
        if not statement:
            continue
        kind = str(row.get("kind") or "note").strip().lower() or "note"
        if _key(kind, statement) in by_key:
            continue
        fact = Fact(
            id=f"fact-{uuid.uuid4().hex[:12]}",
            kind=kind,
            statement=statement,
            corrects=(str(row.get("corrects")).strip() or None) if row.get("corrects") else None,
            source_message_id=source_message_id,
            stated_at=stated_at,
        )
        target = by_id.get(fact.corrects or "")
        if target is not None and target.live:
            target.superseded_by = fact.id
        mem.facts.append(fact)
        by_key[_key(kind, statement)] = fact
        by_id[fact.id] = fact
        added += 1

    if added:
        # ponytail: full-snapshot write per turn that asserts something. Facts are
        # short and most turns assert nothing, so this is kilobytes; if a project
        # ever accumulates thousands, give facts their own table with a row per
        # fact and an index on (project_id, superseded_by).
        store.save_socratic(project_id, STORE_KIND, mem.to_dict())
        logger.info("Recorded %d durable fact(s) for %s.", added, project_id)
    return mem


def forget(project_id: str, fact_id: str) -> tuple["Memory", bool]:
    """Delete one fact outright. Returns the ledger and whether it was there.

    There was no way to remove anything. A fact could be SUPERSEDED (which is
    the right move when the user changes their mind — "I used to think X" is
    itself worth knowing), but a fact recorded in error, or one the user simply
    does not want kept, had no exit: nothing in the codebase deleted a row from
    this ledger, and `DELETE /messages` does not touch it. A memory the user
    cannot edit is a memory they cannot trust.

    This is a real delete, not another supersession: the caller is saying the
    statement should never have been here, so leaving a tombstone that still
    renders under "earlier statements they have replaced" would keep asserting
    it. Facts superseded BY the deleted one are released rather than left
    pointing at nothing.
    """
    mem = load(project_id)
    remaining = [f for f in mem.facts if f.id != fact_id]
    if len(remaining) == len(mem.facts):
        return mem, False
    for f in remaining:
        if f.superseded_by == fact_id:
            f.superseded_by = None
    mem.facts = remaining
    store.save_socratic(project_id, STORE_KIND, mem.to_dict())
    logger.info("Deleted fact %s from %s.", fact_id, project_id)
    return mem, True


def default_block_budget() -> int:
    """Tokens the rendered ledger may occupy: a quarter of the context budget.

    The block used to be documented as un-evictable ("the budget can never reach
    it"), which held right up until a workspace had enough facts to matter: 600
    recorded preferences rendered 41,213 tokens, every call was refused before it
    left the process, and `"hi"` came back as a budget error. A memory that can
    brick the workspace is worse than no memory.

    ONE number, and this is the second half of that fix. It was
    `ContextBudget.detect().available // 4` = 6,375, while `context.build` caps
    the same block at `budget_tokens // 4` = 5,844 — a quarter of two DIFFERENT
    bases, the exact "two formulas over one number" shape that produced the
    original collision. The second cap always bit, and `_clip_tokens` keeps lines
    from the TOP, so it dropped the NEWEST facts and this module's own truthful
    omission line: 5,000 stored facts were reported to the user as "you've stored
    315 preferences … 10 didn't fit". Deriving from the same base as the consumer
    means the second cap never has anything left to take.
    """
    try:
        from app.engines.context import default_budget_tokens

        return max(400, default_budget_tokens() // 4)
    except Exception:  # pragma: no cover - defensive
        return 2_000


def render_block(mem: Memory, budget_tokens: Optional[int] = None) -> str:
    """The fact set, ahead of the transcript and bounded like everything else.

    Always returns a block, even when empty. The empty case is load-bearing: it
    is what stops the model offering to remember something forever in a
    workspace where nothing has been recorded, and it states the scope that the
    storage can actually honour.

    When the ledger outgrows its share of the window the OLDEST live facts are
    the ones left out, and the block says how many — the same rule the
    transcript follows, for the same reason: a block that hides its own
    truncation invites the model to answer as though it had seen everything.
    """
    from app.engines.llm.budget import estimate_tokens

    live = mem.live
    ceiling = default_block_budget() if budget_tokens is None else max(100, int(budget_tokens))
    superseded = len(mem.facts) - len(live)

    def render(keep: int) -> str:
        return _render(live[len(live) - keep:], superseded, len(live) - keep)

    whole = render(len(live))
    if estimate_tokens(whole) <= ceiling:
        return whole
    # Binary search on how many of the NEWEST facts fit. Dropping one at a time
    # is 1.7 seconds on a 2,000-fact ledger, on every chat turn; this is eleven
    # renders. Grouping means cost is not monotone per fact, but it is monotone
    # in the block as a whole, which is what is being bounded.
    low, high = 0, len(live)
    while low < high:
        mid = (low + high + 1) // 2
        if estimate_tokens(render(mid)) <= ceiling:
            low = mid
        else:
            high = mid - 1
    return render(low)


def _render(live: list[Fact], superseded: int, unshown: int) -> str:
    header = (
        "WHAT THEY HAVE TOLD YOU (kept across sessions in THIS workspace only; "
        "nothing carries over to another workspace — say so if they ask you to "
        "remember something everywhere)"
    )
    if not live and not unshown:
        return f"{header}: nothing recorded here yet."

    order = {k: i for i, k in enumerate(KINDS)}
    groups: dict[str, list[Fact]] = {}
    for f in live:
        groups.setdefault(f.kind, []).append(f)
    lines = [f"{header}:"]
    for kind in sorted(groups, key=lambda k: (order.get(k, len(order)), k)):
        lines.append(f"  {kind.replace('_', ' ')}:")
        for f in groups[kind]:
            suffix = f"  [overturns {f.corrects}]" if f.corrects else ""
            lines.append(f"    - {f.statement}{suffix}{' [' + f.id + ']'}")
    if superseded > 0:
        lines.append(
            f"  ({superseded} earlier statement(s) they have since replaced; "
            "do not act on those)"
        )
    if unshown > 0:
        lines.append(
            f"  [{unshown} OLDER statement(s) they made are not shown here — the "
            "ledger is larger than its share of the context. Say you cannot see "
            "them rather than answering as if this were the whole list.]"
        )
    return "\n".join(lines)
