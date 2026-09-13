"""What this workspace already established that bears on THIS turn.

Why this exists
---------------
Measured on the live store: 2,081 messages, 1,277 socratic exchanges, 240 steps,
32 findings and 34 indexed memories, and `retriever.search` is called from ONE
file — `orchestrator._hypothesize_node`, once per run. The agent loop never
retrieves anything. Everything the harness writes down is written for a reader
that does not exist.

This module is that reader. It is NOT a second retriever: `retriever.search` is
the search, it already grades every hit by ladder level, already fuses trust and
recency, and already answers NOT_FOUND rather than handing back a nearest
neighbour. What was missing is the three decisions around it — WHAT TO ASK FOR,
WHAT TO KEEP, and WHAT IT COSTS — and those are the whole of this file.

WHAT TO ASK FOR — derived, and not a second model call
------------------------------------------------------
`understanding.understand()` already ran on this turn, already cost a call, and
already produced the turn's subject: `topics`, the `ask` of each intent, the
`restatement` and the `durable_facts`. Re-deriving any of that here would be one
fact enumerated twice; this reads it.

The query is deliberately in TWO parts, and the split is what makes the
relevance bar below non-vacuous:

  SUBJECT   topics + the columns actually in play. This is what the turn is
            ABOUT, and a hit must touch it to survive.
  WIDENING  the intents' asks, the durable facts, and (when a subject was found
            elsewhere) the restatement. These widen RECALL — they put more
            candidates in front of the bar — and they are explicitly not
            sufficient on their own to clear it.

If both halves came from the same terms the bar would be satisfied by
construction: every hit FTS returned would contain a subject term, because a
subject term would be the only thing it could have matched on. The widening half
is what stops that, and
`test_a_hit_matched_only_by_a_widening_term_is_dropped` is the check that it
still does.

"Columns actually in play" is not "every column in the file". It is the columns
of the step about to run (`focus`), plus the ones the TURN ITSELF NAMES out of
the set `dataset_nature` knows about. A blanket injection of the target column
into every query is how a question about pricing comes back carrying last
Tuesday's churn result — the exact failure the user named.

With no readable turn (an agent run has an OBJECTIVE and no `Understanding`) the
query falls back to the objective, and `derivedFrom` says so. "What this turn is
about" and "what this run is for" are different confidences and the envelope
keeps them apart.

WHAT TO KEEP — measured, not assumed
------------------------------------
Two bars, both read off facts `retriever` already reports:

  1. LADDER LEVEL <= 4. Levels 1-4 are phrase / AND / OR / prefix — all of them
     TERM matches. Level 5 is the trigram substring pass, where "car" matches
     "carbon" and "scar"; a level-5 hit is evidence that some bytes coincide,
     not that anything is about the same subject. `retriever` reports the level
     precisely so a caller can refuse to treat the two as the same answer.
  2. SUBJECT OVERLAP. The hit's own text must contain at least one subject
     token. Measured in the retriever's own tokenizer, so `tenure_months` is one
     term on both sides; a second tokenizer would split it on the underscore and
     silently disagree with the index it is judging.

Anything that clears neither is DROPPED, by name and with the reason. Recalling
something irrelevant is worse than recalling nothing: it spends the context AND
it teaches the model that this block is furniture, after which the block it
would have been right about gets ignored too.

WHAT IT COSTS
-------------
The preamble was just cut 40.8% (6,493 -> 3,844 tokens). Unbounded recall would
hand that straight back. `default_budget()` is a twentieth of what the window
has left once the consumers' own fixed prompt is paid — the same expression
`context.default_budget_tokens()` evaluates, threaded through the model object,
never a constant and never a second scheme. Over budget, items drop from the
TAIL (lowest scoring) and the block says how many went and why, because a
silently shorter block reads as a smaller workspace.

WHERE THE BLOCK GOES. `agent_loop._next_action` appends it as a
`Section(CAT_RECALL, ...)`, and `default_budget()` above is what bounds it.
`context_engine.assemble_prompt_context` briefly also carried a `recall=`
candidate with its own priority, shrink callback and eviction pointer. It had no
production caller — the one live assembler call, `orchestrator.py`'s, passes no
`recall=` — so the claim that recall "competes for the same window" was true of
that code and false of the product, and it is deleted rather than left standing:
two placement schemes for one block is the fact enumerated twice that drifts
next. Moving recall INTO the eviction pass is the better end state and it is two
edits in files this module does not own (`recall=` at the orchestrator call, and
dropping the append here in `agent_loop`).

ABSENCE IS A VALUE
------------------
Four outcomes, and they are four because collapsing any two of them lies:

  OK             something relevant was found.
  NOT_FOUND      the memory was searched and has nothing bearing on this. A real
                 and useful answer — it is what licenses "nothing here bears on
                 that" instead of a guess.
  UNREADABLE     the index would not answer. Nobody knows. NOT "nothing found".
  NOT_ATTEMPTED  nothing was searched — no project, or no subject to search for.
                 The only one that renders as the EMPTY STRING: it is a fact
                 about the harness, not about the workspace, so it has nothing
                 to tell a prompt and must not cost it a paragraph. It is still
                 a value — it is in `status` and `to_dict()`.

A recalled FINDING is a measurement this workspace made, and it arrives with the
gate's verdict on it. A finding the gate BLOCKED must never read as an
established fact; `knowledge.for_context` carries source counts for the same
reason, and this is that defect class in a new place. The established/blocked
split is not re-decided here — it is `retriever`'s own `source` column, which
`_finding_doc` derives from `isTruthCertified` plus a positive evidence trace.
One definition, read twice, never two definitions.

NOT ESTABLISHED IS TWO DIFFERENT THINGS, and collapsing them fabricates a
verdict in the other direction. `source != 'measured'` means either a gate
looked and refused, or NOTHING HAS TESTED IT — an untested hypothesis is the
common case, and rendering it as "the gate BLOCKED it" both invents a decision
and, via "do not repeat it as a result", tells the model to abandon the exact
experiment this workspace owes next. `RecalledItem.gate_ran` is the split, and
it reads `retriever.UNTESTED_STATUS` rather than spelling the sentinel again.

Likewise what a row IS comes from `source`, not from its kind: `_step_doc`
records `source='llm'` for a step with no stdout ("a step with no stdout is
narration"), so a plan step is labelled a planned step and only a step with real
subprocess output is labelled measured output.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional, Sequence

# The retriever's own tokenizer. The relevance bar is measured in the same terms
# the index was built in, or it is measuring something else.
from app.engines.retriever import UNTESTED_STATUS, _tokens, retriever as _default_retriever

logger = logging.getLogger("labrynn.recall")

#: Ladder levels that count as evidence of relevance. 1 phrase, 2 AND, 3 OR,
#: 4 prefix — every one of them a TERM match. 5 is the trigram substring pass
#: and is not a relevance signal (see the module docstring).
MAX_LADDER_LEVEL = 4

#: Candidates asked of the retriever before the bars run. Two bars drop things,
#: so asking for exactly `k` would return fewer than `k` on every turn where
#: either bar bites.
CANDIDATE_MULTIPLIER = 3

#: How much of a hit's own matched span the block carries. The snippet IS the
#: evidence — a recalled item with no quote is a claim about the past with
#: nothing behind it — but a whole finding body would eat the budget alone.
SNIPPET_CHARS = 220

#: Longest query handed to the retriever, in terms. An OR level over 60 terms
#: matches most of the corpus, and the bars then throw nearly all of it away —
#: a full scan to learn nothing.
MAX_QUERY_TERMS = 40

STATUS_OK = "OK"
STATUS_NOT_FOUND = "NOT_FOUND"
STATUS_UNREADABLE = "UNREADABLE"
STATUS_NOT_ATTEMPTED = "NOT_ATTEMPTED"

HEADER = (
    "WHAT THIS WORKSPACE ALREADY ESTABLISHED THAT BEARS ON THIS TURN — retrieved for "
    "this turn's subject, not a dump of its memory. Each line says what it IS: a BLOCKED "
    "item is not a result and must not be repeated as one, and a NOT YET TESTED item is "
    "open work nothing has checked — not a verdict against it."
)

#: What each indexed kind IS, so the reader knows what it is being handed. The
#: keys are joined to `retriever._DOC_BUILDERS` (plus `message`, which the
#: retriever syncs without a builder entry) by
#: `test_every_indexed_kind_has_a_label` — a kind added to the index and not
#: here would otherwise render as a bare, unattributed sentence.
_KIND_LABEL = {
    "finding": "finding",
    "hypothesis": "hypothesis",
    "step": "measured output",
    "message": "said in this workspace",
}

#: What to call a row whose OWN `source` column says nothing measured it. Only
#: `step` needs an entry: its label above asserts a measurement, and
#: `retriever._step_doc` sets `source='llm'` for a step with no stdout -- "a step
#: with no stdout is narration", in the retriever's own words. Rendering that as
#: "measured output" hands a model-authored plan step to the next turn as this
#: workspace's measurement, which is the absence-rendered-as-data defect one
#: door over from a fabricated gate verdict. The label is DERIVED from `source`
#: rather than fixed per kind because `source` is where that fact already lives;
#: `test_no_label_claims_measurement_for_an_unmeasured_row` is the join.
_UNMEASURED_LABEL = {"step": "planned step -- no output was captured"}

#: Kinds that went through a gate and therefore have a verdict to carry. A user
#: MESSAGE was never gated, so labelling it "not established" would be a
#: fabricated verdict — the inverse of the bug this labelling exists to stop.
_GATED_KINDS = ("finding", "hypothesis")


def default_budget(llm: Any = None) -> int:
    """Tokens one recall block may occupy.

    A twentieth of what the window has for content once the consumers' fixed
    prompt is paid — the same expression `context.default_budget_tokens()`
    evaluates, with the model object threaded through it. That function takes no
    `llm`, so calling it directly would budget a 200k-window model as if it had
    32k; `test_the_budget_is_the_shared_derivation` is the mechanical join that
    fails if the two ever stop agreeing.

    The floor is one rendered item: below that the block can only be a header
    over nothing, which is worse than no block.
    """
    try:
        from app.engines.context import consumer_reserve_tokens
        from app.engines.context_engine import ContextBudget

        return max(150, ContextBudget.for_prompt(consumer_reserve_tokens(), llm=llm).available // 20)
    except Exception:  # pragma: no cover - defensive, matches affordances' fallback
        logger.debug("window detection unavailable; using a conservative recall budget")
        return 300


# ----------------------------------------------------------------------
# WHAT TO ASK FOR
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class RecallQuery:
    """The turn's subject, and the terms that only widen the search for it."""

    subject: tuple[str, ...]
    widening: tuple[str, ...]
    #: "turn" (a read `Understanding`), "objective" (a run with no turn), or
    #: "none". Two different confidences about what the query even is.
    derived_from: str

    @property
    def text(self) -> str:
        terms: list[str] = []
        for term in (*self.subject, *self.widening):
            if term not in terms:
                terms.append(term)
        return " ".join(terms[:MAX_QUERY_TERMS])

    @property
    def subject_tokens(self) -> set[str]:
        return {t for term in self.subject for t in _tokens(term)}

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "subject": list(self.subject),
            "widening": list(self.widening),
            "derivedFrom": self.derived_from,
        }


def named_columns(nature: Any) -> tuple[str, ...]:
    """The column names `dataset_nature` knows about, for THIS dataset.

    `DatasetNature` deliberately has no `to_dict()` and carries no full column
    list — it carries the columns it formed an opinion about. That set is
    exactly the right one here: a column the nature can name is a column
    something has been established about, and the rest are just strings.
    """
    if nature is None:
        return ()
    out: list[str] = []
    for value in (getattr(nature, "target", None), getattr(nature, "order_column", None)):
        if value:
            out.append(str(value))
    for row in getattr(nature, "grouping", None) or ():
        if isinstance(row, dict) and row.get("column"):
            out.append(str(row["column"]))
    for row in getattr(nature, "protected", None) or ():
        if isinstance(row, dict) and row.get("name"):
            out.append(str(row["name"]))
    out += [str(c) for c in (getattr(nature, "quarantined_columns", ()) or ())]
    return tuple(dict.fromkeys(out))


def build_query(
    understanding: Any = None,
    *,
    objective: str = "",
    nature: Any = None,
    focus: Sequence[str] = (),
) -> RecallQuery:
    """This turn's retrieval query, read off work that has already been done.

    `focus` is the columns of the step about to run — the feature and target of
    the test being set up. They are in play by definition, whatever words the
    turn used.
    """
    subject: list[str] = [str(c) for c in focus if c]
    widening: list[str] = []
    derived_from = "none"

    readable = bool(understanding is not None and getattr(understanding, "readable", False))
    if readable:
        derived_from = "turn"
        subject += [str(t) for t in (getattr(understanding, "topics", None) or []) if t]
        for intent in getattr(understanding, "intents", None) or []:
            ask = str(getattr(intent, "ask", "") or "")
            if ask:
                widening.append(ask)
        for fact in getattr(understanding, "durable_facts", None) or []:
            if isinstance(fact, dict):
                text = fact.get("text") or fact.get("fact") or fact.get("statement")
                if text:
                    widening.append(str(text))
        restatement = str(getattr(understanding, "restatement", "") or "")
        if restatement and not subject:
            # Only when nothing else named a subject. The restatement is a whole
            # sentence; promoting it to SUBJECT would make the bar match on
            # "customers" or "month", and the block would fill with whatever
            # happens to share an ordinary word with the question.
            subject.append(restatement)
        elif restatement:
            widening.append(restatement)
    elif objective:
        # An agent run has no turn. The objective is what this run is FOR, which
        # is a coarser thing than what this turn is about, and the envelope says
        # so rather than presenting them as the same confidence.
        derived_from = "objective"
        subject.append(str(objective))

    # Columns the turn itself names, out of the ones this dataset has. Not every
    # column: a blanket injection recalls last Tuesday on every question.
    said = {t for term in (*subject, *widening) for t in _tokens(term)}
    for column in named_columns(nature):
        if column not in subject and set(_tokens(column)) & said:
            subject.append(column)

    return RecallQuery(
        subject=tuple(dict.fromkeys(subject)),
        widening=tuple(dict.fromkeys(widening)),
        derived_from=derived_from,
    )


# ----------------------------------------------------------------------
# WHAT COMES BACK
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class RecalledItem:
    kind: str
    title: str
    snippet: str
    #: The gate's own verdict string, verbatim (`VERIFIED_EMPIRICAL_FACT`,
    #: `POTENTIAL_FALSE_POSITIVE`, `refuted`, ...) or "" for an ungated kind.
    verdict: str
    #: `retriever`'s `source == "measured"`, which IS the gate outcome — see
    #: `_finding_doc`. Not a second derivation of "did this pass".
    established: bool
    confidence: Optional[float]
    ref_id: str
    score: float

    @property
    def label(self) -> str:
        """What this row IS, read off its own `source` and not off its kind."""
        if not self.established and self.kind in _UNMEASURED_LABEL:
            return _UNMEASURED_LABEL[self.kind]
        return _KIND_LABEL.get(self.kind, self.kind)

    @property
    def gate_ran(self) -> bool:
        """Did anything actually decide this, or has nothing looked yet?

        `established` is False for two completely different reasons and only one
        of them is a verdict: a gate looked and refused, or nothing has tested
        it at all. `UNTESTED_STATUS` is the retriever's own sentinel for the
        second — imported, not re-spelled here, because "no gate has run" must
        not become the fact enumerated twice.
        """
        return bool(self.verdict) and self.verdict != UNTESTED_STATUS

    def render(self) -> str:
        head = f"  - [{self.label}] {self.title or '(untitled)'}"
        bits: list[str] = []
        if self.kind in _GATED_KINDS and not self.established and self.gate_ran:
            # The whole point of carrying the verdict. Said first, in the words
            # that stop it being read as a result, because a blocked finding
            # rendered as a plain sentence is indistinguishable from one that
            # passed — and the model has no other way to tell.
            head += "  -- NOT ESTABLISHED: this workspace's gate BLOCKED it"
            bits.append(f"verdict: {self.verdict or 'no verdict recorded'}")
            bits.append("do not repeat it as a result; it is here so it is not re-proposed")
        elif self.kind in _GATED_KINDS and not self.established:
            # Nothing has tested this. Saying a gate BLOCKED it asserts a
            # decision no gate made — the same fabricated verdict this labelling
            # exists to stop, one kind over from the user message it already
            # guards. Worse than cosmetic: the BLOCKED branch's
            # "do not repeat it as a result" would tell the model to drop an
            # untested hypothesis, which is the exact work this workspace still
            # owes. So it is named as open work instead.
            head += "  -- NOT YET TESTED: nothing in this workspace has checked it"
            bits.append(f"status: {self.verdict or UNTESTED_STATUS}")
            bits.append("a proposal, not a result -- testing it may be this turn's work")
        elif self.verdict:
            bits.append(f"verdict: {self.verdict}")
        if self.confidence is not None:
            bits.append(f"gate confidence: {self.confidence}")
        if self.ref_id:
            bits.append(f"id: {self.ref_id}")
        lines = [head]
        if bits:
            lines.append("      " + " | ".join(bits))
        if self.snippet:
            lines.append(f'      matched: "{self.snippet}"')
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "title": self.title,
            "snippet": self.snippet,
            "verdict": self.verdict,
            "label": self.label,
            "established": self.established,
            # `established: false` is two different states and a consumer that
            # cannot tell them apart re-makes the fabricated-verdict bug in its
            # own renderer. False here means nothing has tested it.
            "gateRan": self.gate_ran,
            "confidence": self.confidence,
            "refId": self.ref_id,
            "score": self.score,
        }


@dataclass
class Recall:
    """One turn's recall, with everything it refused and why."""

    status: str
    query: RecallQuery
    items: list[RecalledItem] = field(default_factory=list)
    #: {"title": ..., "reason": ...} for every candidate that did not survive.
    dropped: list[dict[str, str]] = field(default_factory=list)
    #: One honest sentence about how this answer was reached.
    note: str = ""
    ladder_level: Optional[int] = None
    ladder_name: str = ""
    candidates: int = 0
    budget_tokens: int = 0

    def render(self, budget_tokens: Optional[int] = None) -> str:
        """The block, inside its budget, saying what it dropped.

        Every non-OK status renders as ONE line. A header standing over nothing
        asserts that the workspace was searched and is empty, which is only one
        of the three ways to have no items.
        """
        if self.status == STATUS_NOT_ATTEMPTED:
            # The one outcome of the four with NOTHING to tell a prompt. The
            # other three are answers about the workspace (searched and empty /
            # unreadable / here is what it holds); this one is the harness
            # saying it did not look, and a turn that named no subject should
            # cost zero tokens, not a paragraph telling the model to go ask.
            # `agent_loop` appends this block only `if memory:`, so "" is how
            # "hi" recalls nothing. The outcome is NOT lost — `status` and
            # `to_dict()` still carry it, which is where a consumer that needs
            # the four-way distinction (the API, a test) reads it.
            return ""
        if self.status == STATUS_UNREADABLE:
            return (
                f"RECALL: COULD NOT BE READ -- {self.note} UNKNOWN, not empty: this workspace "
                "may hold directly relevant prior results. Treat this turn as if none of them "
                "have been checked, and say so rather than asserting nothing was found."
            )
        if self.status == STATUS_NOT_FOUND or not self.items:
            return (
                f"RECALL: nothing this workspace has established bears on {self.subject_phrase()}. "
                f"{self.note} That is an answer, not a gap -- it was searched."
            )

        ceiling = self.budget_tokens if budget_tokens is None else max(120, int(budget_tokens))
        from app.engines.context_engine import estimate_tokens

        rendered = [i.render() for i in self.items]
        kept = list(rendered)
        while kept:
            cut = len(rendered) - len(kept)
            note = (
                [f"  ({cut} further recalled item(s) omitted for context budget -- the "
                 "lowest-scoring ones. Their absence is a budget fact, not a fact about "
                 "this workspace.)"]
                if cut else []
            )
            text = "\n".join([self._head()] + kept + note)
            if estimate_tokens(text) <= ceiling:
                return text
            kept.pop()
        # Not one item fits. The HEADER goes with them: over zero items it
        # asserts the workspace was searched and had nothing, which is exactly
        # what did not happen.
        return (
            f"  ({len(rendered)} recalled item(s) omitted entirely for context budget -- this "
            "says NOTHING about what this workspace has established; ask it directly.)"
        )

    def subject_phrase(self) -> str:
        """The subject terms as prose, for a sentence that has to name them."""
        subject = ", ".join(self.query.subject[:4]) or "this turn"
        source = (
            "the turn's own subject" if self.query.derived_from == "turn"
            else "this run's objective" if self.query.derived_from == "objective"
            else "no stated subject"
        )
        return f"{subject} (from {source})"

    def _head(self) -> str:
        for_relevance = sum(1 for d in self.dropped if d.get("reason") != "budget")
        tail = (
            f" {for_relevance} other retrieved item(s) did not clear the relevance bar "
            "and were dropped."
            if for_relevance else ""
        )
        return (
            f"{HEADER}\nRetrieved for: {self.subject_phrase()}; "
            # "cleared the relevance bar", not "kept": the budget note below can
            # still cut some of these, and a head claiming N were kept over a
            # tail saying 2 were dropped is the block disagreeing with itself.
            f"{len(self.items)} of {self.candidates} retrieved cleared the relevance bar "
            f"(match level {self.ladder_level} -- {self.ladder_name}).{tail}"
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "query": self.query.to_dict(),
            "items": [i.to_dict() for i in self.items],
            "dropped": list(self.dropped),
            "note": self.note,
            "ladderLevel": self.ladder_level,
            "ladderName": self.ladder_name,
            "candidates": self.candidates,
            "budgetTokens": self.budget_tokens,
        }


def recall(
    project_id: str,
    *,
    understanding: Any = None,
    objective: str = "",
    nature: Any = None,
    focus: Sequence[str] = (),
    kinds: Optional[Iterable[str]] = None,
    k: int = 4,
    budget_tokens: Optional[int] = None,
    llm: Any = None,
    search: Any = None,
) -> Recall:
    """Recall what bears on this turn. Never raises; never dumps.

    `search` is the injection seam for the one call this makes — the real
    `retriever.search` by default. Nothing else here touches the store, and
    nothing here calls a model: the query was already paid for by
    `understanding`, and a second model call to decide what to remember would
    cost more than the thing being remembered.
    """
    query = build_query(understanding, objective=objective, nature=nature, focus=focus)
    ceiling = default_budget(llm) if budget_tokens is None else max(120, int(budget_tokens))
    out = Recall(status=STATUS_NOT_ATTEMPTED, query=query, budget_tokens=ceiling)

    if not project_id:
        out.note = "no project was in scope, so there was no memory to search."
        return out
    if not query.subject:
        # Not a failure: a turn with no subject (small talk, an empty message)
        # has nothing to look up, and a search on the empty string would return
        # the whole corpus ranked by recency, which is the dump this replaces.
        out.note = "this turn named no subject to look up."
        return out

    fn = search or _default_retriever.search
    try:
        envelope = fn(
            query.text,
            project_id,
            k=max(k * CANDIDATE_MULTIPLIER, k),
            kinds=list(kinds) if kinds else None,
        )
    except Exception as exc:  # the index would not answer
        logger.warning("recall could not read the memory index: %s", exc, exc_info=True)
        out.status = STATUS_UNREADABLE
        out.note = f"the memory index would not answer ({type(exc).__name__})."
        return out

    results = list(envelope.get("results") or [])
    out.candidates = len(results)
    out.ladder_level = envelope.get("ladderLevel")
    out.ladder_name = str(envelope.get("ladderName") or "")

    if envelope.get("status") != "OK" or not results:
        out.status = STATUS_NOT_FOUND
        out.note = (
            f"The index answered {envelope.get('status')} for these terms over this project's "
            "own memory."
        )
        return out

    level = envelope.get("ladderLevel")
    if isinstance(level, int) and level > MAX_LADDER_LEVEL:
        # The whole result set came from the substring pass. Not one of these is
        # evidence of shared subject matter, so none of them survive — and
        # saying WHICH level fired is why `retriever` reports it.
        out.status = STATUS_NOT_FOUND
        out.dropped = [
            {"title": str(h.get("title") or ""),
             "reason": f"matched only at level {level} (substring)"}
            for h in results
        ]
        out.note = (
            f"Everything the index returned matched only at level {level} "
            f"({envelope.get('ladderName')}) -- coinciding characters, not a shared subject."
        )
        return out

    subject_tokens = query.subject_tokens
    kept: list[RecalledItem] = []
    for hit in results:
        title = str(hit.get("title") or "")
        snippet = str(hit.get("snippet") or "")[:SNIPPET_CHARS]
        if subject_tokens and not (subject_tokens & set(_tokens(f"{title} {snippet}"))):
            out.dropped.append({
                "title": title,
                "reason": (
                    "matched only a widening term, not the subject of this turn "
                    f"({', '.join(sorted(subject_tokens)[:4])})"
                ),
            })
            continue
        kept.append(
            RecalledItem(
                kind=str(hit.get("kind") or ""),
                title=title,
                snippet=snippet,
                verdict=str(hit.get("status") or ""),
                # The gate's answer, read from where it was already computed.
                established=hit.get("source") == "measured",
                confidence=hit.get("confidence"),
                ref_id=str(hit.get("refId") or ""),
                score=float(hit.get("score") or 0.0),
            )
        )
        if len(kept) >= k:
            break

    if not kept:
        out.status = STATUS_NOT_FOUND
        out.note = (
            f"{len(results)} item(s) matched the query's wider terms, but none of them touched "
            f"{out.subject_phrase()} -- so none of them bears on this turn."
        )
        return out

    out.status = STATUS_OK
    out.items = kept
    out.note = f"matched at level {level} ({envelope.get('ladderName')})."
    return out
