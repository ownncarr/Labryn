"""Is this the same thing under another name?

THE ONLY GUARDRAIL CLAUSE WITH NO ENFORCER, AND THE EASIEST TO FAKE
-------------------------------------------------------------------
The rule this project already holds itself to: no "new algorithm" claim unless
it beats baselines on held-out instances, correctness is tested, **novelty
search finds no close match**, limitations are documented, and results
reproduce from scratch. Every clause but one already has a place in the harness
that enforces it. This module is that place for the one that did not.

It is also the clause that is cheapest to fake, because the honest output and
the fraudulent output are the same sentence. *"No close match found"* is true
of a system that read the whole literature and true of a system that read
nothing, and a reader cannot tell which they were handed. **So this module
never emits that sentence without the corpus attached to it.**

WHAT IT COMPARES: MECHANISM, NOT NAME
-------------------------------------
`compare()` does not read `Mechanism.name`. It cannot — the parameter it
receives is the step tuple. That is not an oversight to be tidied up later; it
is the property being asserted, and the test that renames a mechanism and gets
the same verdict is the proof. Naming is where novelty claims actually go
wrong: a rediscovery arrives with a new name, and a genuinely different method
frequently arrives with an old one.

WHAT IT CANNOT SEE, STATED SO NOBODY TRUSTS IT FURTHER THAN IT GOES
--------------------------------------------------------------------
There is no literature corpus on this machine. Therefore:

  * a `possibly_novel` result means **"nothing in the material THIS RUN read
    resembles it"**, and it never means "this is new";
  * the strongest verdict available is `novel_but_unproven`, and the word
    `unproven` is permanent, because no corpus reachable from here can
    establish absence;
  * with no corpus at all the answer is not a verdict. It is `UNCHECKED`, which
    this project already treats as first-class in `objective.check` and never
    folds into a pass.

Three further blind spots, recorded because a stated limit is worth more than
an unstated capability:

  1. it compares step PHRASES lexically, so the same mechanism written in two
     vocabularies reads as two mechanisms (see the ceiling note on `_tokens`);
  2. it is order-insensitive — two methods doing the same operations in a
     different order are the same to it, and sometimes that is exactly wrong;
  3. it only knows what the caller handed it, so an approach nobody mapped is
     invisible, and it says so via `Corpus.unread`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable, Sequence

#: The four verdicts the user named, plus the precondition failure that is not
#: a verdict at all. Ordered weakest claim to strongest, and note that the
#: strongest one still contains the word `unproven`.
KNOWN = "known"
VARIANT = "variant"
POSSIBLY_NOVEL = "possibly_novel"
NOVEL_BUT_UNPROVEN = "novel_but_unproven"
UNCHECKED = "unchecked_no_corpus"

#: Mechanism overlap at or above this is the same method wearing a different
#: name. Below the second, nothing in what was read is close.
#:
#: These are policy, not fitted: they were chosen to make one substituted step
#: out of four read as a `variant` and two out of four read as `possibly_novel`,
#: which is the coarsest distinction a step-level comparison can honestly
#: support. They are stated here rather than buried in the function so that
#: moving one is a visible act.
SAME_AT = 0.75
RELATED_AT = 0.40

#: A candidate that does EVERYTHING a known method does, and more, is a
#: variation on that method however little of it the overlap notices. This is
#: subsumption rather than similarity and it needs its own rule, because
#: Jaccard punishes the extra steps: MEASURED on this build's own lexicon
#: demonstration, a candidate that is front-coding followed by pair
#: substitution scored 0.39 against front-coding — one point under
#: `RELATED_AT` — and would have been reported `possibly_novel` for the crime
#: of being longer than the method it contains.
#:
#: The number was NOT moved to fix that case. Moving a threshold to make one
#: demonstration read better is how a general check acquires a fitted
#: constant; a combination of two known methods being called novel is a
#: different defect and it gets a different rule.
SUBSUMES_AT = 0.9

#: Words that appear in any description of any method and carry no mechanism.
#: Kept deliberately short: a long stoplist starts deleting the domain nouns
#: that are the only thing distinguishing two mechanisms from each other.
_STOP = frozenset({
    "the", "a", "an", "of", "to", "and", "or", "in", "on", "by", "for", "with",
    "then", "each", "every", "is", "are", "it", "its", "that", "this", "at",
})

_WORD = re.compile(r"[a-z0-9]+")


def _tokens(steps: Iterable[str]) -> frozenset[str]:
    """A mechanism as the bag of words its steps are made of.

    ponytail: this is a LEXICAL comparison of mechanism descriptions, not a
    semantic one — "pick the shortest remaining task" and "select the operation
    with minimum duration" describe one mechanism and share one token. The
    ceiling is real and it errs toward calling a rediscovery novel, which is
    the dangerous direction, which is why `Novelty.because` says so in every
    verdict this module emits. Upgrade path is an embedding or a model-run
    alignment of step lists; do not upgrade it silently, because the thresholds
    above were chosen for token overlap and would mean something else.
    """
    out: set[str] = set()
    for step in steps:
        out.update(w for w in _WORD.findall(str(step).lower()) if w not in _STOP)
    return frozenset(out)


def _overlap(a: frozenset[str], b: frozenset[str]) -> float:
    """Jaccard. Symmetric on purpose: a candidate that is a known method plus
    one extra flourish, and a known method that is the candidate plus one, are
    the same discovery and should not get different verdicts."""
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


# ---------------------------------------------------------------------------
# What is being compared, and what it is compared against
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Mechanism:
    """How something works. `name` is a label for the report and is never read
    by `compare` — see the module docstring."""

    name: str
    steps: tuple[str, ...]
    source: str = ""


@dataclass(frozen=True)
class Corpus:
    """Everything this run actually read, and everything it did not.

    `declares_coverage` is the caller ASSERTING that these entries are a fair
    survey of the field for this goal. It is the only thing that unlocks the
    word `novel`, it defaults to False, and nothing in this module can verify
    it — which is why it is recorded in the output as a declaration rather than
    used as a fact. A reader who distrusts the declaration can see it and
    discount the verdict, which is not possible when it is implicit.
    """

    entries: tuple[Mechanism, ...] = ()
    sources: tuple[str, ...] = ()
    declares_coverage: bool = False
    #: Material that EXISTS and was not read. The honest half of the record —
    #: the published literature is always in here, by name.
    unread: tuple[str, ...] = (
        "the published literature: no literature corpus is reachable from this "
        "machine, so absence of a match here is not absence of prior art",
    )

    def as_dict(self) -> dict[str, Any]:
        return {
            "size": len(self.entries),
            "entries": [m.name for m in self.entries],
            "sources": list(self.sources),
            "declaresCoverage": self.declares_coverage,
            "unread": list(self.unread),
        }


def corpus_from_approaches(approaches: Sequence[Any], *,
                           declares_coverage: bool = False) -> Corpus:
    """The mapped baselines ARE a corpus — small, honest, and exactly as wide
    as the run's own reading.

    This is the only corpus builder that can be trusted without argument,
    because the mechanisms in it were written down by whoever mapped the
    approach rather than parsed out of prose. It is also, by construction,
    narrow: it can catch "your idea is the dispatch rule you already tested"
    and it can catch nothing else, and `declares_coverage` stays False unless a
    caller takes responsibility for saying otherwise.
    """
    entries = tuple(
        Mechanism(name=str(getattr(a, "name", "")),
                  steps=tuple(getattr(a, "mechanism", ()) or ()),
                  source=str(getattr(a, "source", "") or ""))
        for a in approaches if getattr(a, "mechanism", None)
    )
    return Corpus(
        entries=entries,
        sources=tuple(sorted({m.source or "UNSOURCED" for m in entries})),
        declares_coverage=declares_coverage,
    )


def corpus_note_for_project(project_id: str) -> tuple[str, ...]:
    """What the project's knowledge base holds that this module CANNOT read.

    Corroborated claims are prose. Turning prose into a mechanism is a model's
    job and a model's guess, and a guessed mechanism compared against a real
    one produces a confident verdict out of an invention. So the claims are
    counted and named as unread rather than parsed — the count is useful (it
    tells a reader how much material was skipped) and the parse would not be.
    """
    try:
        from app.engines import knowledge

        claims = knowledge.list_claims(project_id) or []
    except Exception:
        return ("the project knowledge base could not be read at all",)
    if not claims:
        return ()
    return (f"{len(claims)} corroborated claim(s) in the project knowledge base: "
            "prose this checker cannot turn into a mechanism without guessing",)


# ---------------------------------------------------------------------------
# The verdict
# ---------------------------------------------------------------------------
@dataclass
class Novelty:
    verdict: str
    overlap: float = 0.0
    closest: str = ""
    corpus_size: int = 0
    sources: tuple[str, ...] = ()
    unread: tuple[str, ...] = ()
    declared_coverage: bool = False
    #: A corpus entry whose every step this candidate also performs. Recorded
    #: separately from `overlap` so a reader can see which rule spoke.
    subsumes: str = ""

    @property
    def claimable(self) -> bool:
        """May the run use the word NEW?

        Only the two no-match verdicts, and never `UNCHECKED`. This is the
        single property that keeps "novelty search finds no close match" from
        being satisfied by a search that did not happen.
        """
        return self.verdict in (POSSIBLY_NOVEL, NOVEL_BUT_UNPROVEN)

    @property
    def because(self) -> str:
        if self.verdict == UNCHECKED:
            return ("nothing was read, so there is no novelty result — not a negative "
                    "one. A 'no close match' from an empty corpus is the most "
                    "misleading sentence this engine could produce, so it is refused")
        scope = (f"{self.corpus_size} mechanism(s) this run read"
                 + (f", from {', '.join(self.sources)}" if self.sources else ""))
        if self.verdict == KNOWN:
            return (f"the mechanism overlaps {self.overlap:.0%} with {self.closest}, "
                    f"out of {scope} — this is that method, whatever it is called")
        if self.verdict == VARIANT and self.subsumes and self.overlap < RELATED_AT:
            return (f"it does everything {self.subsumes} does and more, out of {scope} "
                    "— a method built on a known one is a variation on it, however "
                    "much else it adds")
        if self.verdict == VARIANT:
            return (f"the mechanism overlaps {self.overlap:.0%} with {self.closest}, "
                    f"out of {scope} — a variation on it, not a departure from it")
        if self.verdict == POSSIBLY_NOVEL:
            return (f"nothing in the {scope} is closer than {self.overlap:.0%}, and "
                    "that corpus does NOT claim to cover the field, so this says "
                    "only that the run did not recognise it")
        return (f"nothing in the {scope} is closer than {self.overlap:.0%}, and the "
                "corpus was declared to cover the field — which is a DECLARATION, "
                "not a proof, and is why this verdict still says unproven")

    def as_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "claimable": self.claimable,
            "overlap": round(self.overlap, 4),
            "closest": self.closest,
            "subsumes": self.subsumes,
            "corpusSize": self.corpus_size,
            "sources": list(self.sources),
            "cannotSee": list(self.unread),
            "declaredCoverage": self.declared_coverage,
            "because": self.because,
            "comparedOn": "mechanism steps; the name is never read",
        }


def compare(mechanism: Sequence[str], corpus: Corpus) -> Novelty:
    """The candidate's mechanism against everything the run read.

    Takes the STEPS, not a `Mechanism`, so that there is no name in scope to
    accidentally consult. The signature is the enforcement.
    """
    unread = tuple(corpus.unread)
    if not corpus.entries:
        # A PRECONDITION FAILURE, not a pass. The whole module exists for this
        # branch: an empty corpus is the condition under which a novelty
        # checker is most likely to be believed and least entitled to be.
        return Novelty(verdict=UNCHECKED, corpus_size=0,
                       sources=tuple(corpus.sources), unread=unread,
                       declared_coverage=corpus.declares_coverage)

    mine = _tokens(mechanism)
    best, closest, subsumed = 0.0, "", ""
    for entry in corpus.entries:
        theirs = _tokens(entry.steps)
        score = _overlap(mine, theirs)
        if score > best:
            best, closest = score, entry.name
        # Does the candidate do everything this method does? Then whatever else
        # it does, it is built on it. Recorded separately from the overlap so a
        # reader can see WHICH rule produced the verdict.
        if theirs and len(mine & theirs) / len(theirs) >= SUBSUMES_AT:
            subsumed = subsumed or entry.name

    if best >= SAME_AT:
        verdict = KNOWN
    elif best >= RELATED_AT or subsumed:
        verdict = VARIANT
        if subsumed and best < RELATED_AT:
            closest = subsumed
    elif corpus.declares_coverage:
        verdict = NOVEL_BUT_UNPROVEN
    else:
        verdict = POSSIBLY_NOVEL
    return Novelty(verdict=verdict, overlap=best, closest=closest,
                   corpus_size=len(corpus.entries), sources=tuple(corpus.sources),
                   unread=unread, declared_coverage=corpus.declares_coverage,
                   subsumes=subsumed)
