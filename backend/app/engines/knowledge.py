"""The knowledge base: claims read from the world, and what keeps them honest.

Search and page-reading do not exist here to find datasets. They exist so the
agent can build context out of what the world says — and the moment you do that,
the failure mode changes. A dataset is wrong loudly; a scraped sentence is wrong
quietly, in the agent's own voice, three turns later.

THE ONE IDEA THIS RESTS ON: A SCRAPED CLAIM IS NOT A MEASUREMENT.

`fact_checker_engine.py` grounds a claim by matching its numbers against the
run's OWN execution output. That machinery cannot be pointed at the open web:
there is no measurement anywhere behind "transformers scale sub-quadratically",
so there is nothing to match. Reusing it would produce a verdict of exactly the
strength this product exists to refuse — certified-looking, and resting on
nothing. So external knowledge gets its own, DELIBERATELY WEAKER vocabulary, and
the weakness is the honesty:

    unchecked       fetched, never re-derived. MUST NOT enter the agent's
                    context as fact — `for_context` will not return it.
    corroborated    N INDEPENDENT sources carry it, and N is recorded.
    uncorroborated  we looked and found exactly one independent source, and it
                    says so. Different from `unchecked`: "nobody has checked"
                    and "checked, one source" are different facts.
    contradicted    another source says the opposite. BOTH quotes are kept and
                    the claim is withheld. It is never resolved by counting.
    stale           the source no longer contains the quote the claim rested on.

Five rules, each a claim about honesty rather than a preference:

1. A CLAIM WITH NO QUOTE IS NOT A CLAIM. "the page said so" cannot be
   re-checked by anyone, ever. Every piece of evidence here carries the exact
   span AND the sha256 of the page it came from, which is what makes staleness
   DETECTABLE rather than assumed.
2. INDEPENDENCE IS BY REGISTRABLE DOMAIN (see `domain_of`), never by URL. Three
   pages on one site are ONE source. Counting URLs is precisely how a content
   farm corroborates itself and a knowledge base fills with confident nonsense.
   A paper id (`paper_id`) only ever MERGES two domains into one source — the
   preprint mirror and the publisher's copy are one voice — and can never split
   one domain into two (`_sources`).
3. A CONTRADICTION IS RECORDED, NEVER VOTED AWAY. "two sources against one" is
   not truth; resolving by count is how a majority of bad sources wins.
4. NOTHING IS EVER "TRUE". There is no `is_true` field and there must never be
   one. The store holds "N independent sources, last checked <when>".
5. RE-CHECKING IS RE-DERIVING. `recheck` asks the only question that has an
   answer: does this page still contain that quote? A claim whose source moved
   under it goes `stale` and is REPORTED — not silently dropped, and not
   silently kept.

THE SEAM WITH ACQUISITION. A read page is a plain dict:

    {url, finalUrl, title, fetchedAt, sha256, text, contentType, statusCode,
     doi, arxivId}

`doi`/`arxivId` are part of it (`acquire.identifiers_in`, merged in at the end
of `read_page`) and are READ here, never re-derived: a second regex pair for the
same fact is a copy that drifts, and this one had.

Acquisition produces that and NEVER a verdict; this module consumes it and
produces CLAIMS. That module is deliberately not imported here — the input is
the shape, not the implementation, so either half can be tested with a literal.
`tests/test_knowledge.py` builds its pages through `acquire.identifiers_in`, so
the two halves are held to the same field names mechanically.
"""
from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, replace as _replace
from datetime import datetime, timezone
from typing import Any, Iterable, Optional
from urllib.parse import urlsplit

from app import store

logger = logging.getLogger("labrynn.knowledge")

#: The verdict vocabulary. Weaker than `fact_checker_engine`'s on purpose — see
#: the module docstring. `Claim.verdict` is the only thing that produces one.
UNCHECKED = "unchecked"
CORROBORATED = "corroborated"
UNCORROBORATED = "uncorroborated"
CONTRADICTED = "contradicted"
STALE = "stale"

#: The whole vocabulary, in one place. A sixth verdict added without a line in
#: `_WITHHELD_REASONS` used to make `withheld()` raise KeyError instead of
#: reporting — i.e. the reporting half failing on exactly the claim it exists to
#: report. A test asserts these two partition each other.
VERDICTS = (UNCHECKED, CORROBORATED, UNCORROBORATED, CONTRADICTED, STALE)

#: Verdicts whose claims may be put in front of the model as context. Derived
#: from here by `for_context` rather than re-listed there, so widening what the
#: agent is told is a one-line edit in one place that a test watches.
CONTEXT_SAFE = (CORROBORATED, UNCORROBORATED)


class ClaimRefused(ValueError):
    """A claim, or a check, that could not be recorded honestly.

    Every message says what to DO, not merely what was wrong: a refusal the
    caller cannot act on just gets retried with the same bad input.
    """


# ---------------------------------------------------------------------------
# Independence
# ---------------------------------------------------------------------------
#: Second-level labels that are really part of the public suffix under a
#: two-letter ccTLD: `bbc.co.uk` and `example.co.uk` are DIFFERENT publishers,
#: and the naive `split('.')[-2]` reads both as "co" — i.e. as the same source,
#: which is the exact way three pages of nonsense corroborate each other.
_CCTLD_SECOND_LEVELS = frozenset(
    {"co", "com", "org", "net", "ac", "edu", "gov", "govt", "gob", "or", "ne",
     "go", "sch", "mil", "int", "nom", "web", "biz", "info"}
)


def domain_of(url: str) -> str:
    """The REGISTRABLE domain of a URL — the unit of source independence.

    news.bbc.co.uk -> bbc.co.uk, and example.co.uk stays distinct from it.
    a.b.example.com -> example.com. An IP literal is its own identity.

    ponytail: this is a rule, not the real Public Suffix List — no dependency,
    no 10k-line table to keep current. Its ceiling is hosting suffixes it does
    not know about: `alice.github.io` and `bob.github.io` both read as
    `github.io`, so two unrelated authors count as ONE source. That error
    UNDER-counts independence, which withholds a claim that deserved to be
    corroborated. The opposite error — splitting one publisher into three
    "independent" sources — is the one that ships false knowledge, and the rule
    cannot make it. Upgrade path: vendor a PSL snapshot behind this same
    function if the under-counting ever costs something real.
    """
    host = (urlsplit(url.strip()).hostname or "").strip(".").lower()
    if not host:
        raise ClaimRefused(
            f"{url!r} has no host, so the claim has no source identity. "
            "Pass the absolute URL the page was fetched from (https://host/path)."
        )
    labels = host.split(".")
    # An IPv4/IPv6 literal has no registrable domain; it IS the identity.
    if ":" in host or labels[-1].isdigit():
        return host
    if len(labels) <= 2:
        return host
    if len(labels[-1]) == 2 and labels[-2] in _CCTLD_SECOND_LEVELS:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def paper_id(page: dict[str, Any]) -> Optional[str]:
    """The paper id ACQUISITION already stamped on this page, normalised.

    A URL rots; a DOI does not. But this does NOT re-derive one — the read-page
    dict already carries `doi` and `arxivId` (see the seam note above), lifted
    out by `acquire.identifiers_in`. A second pair of regexes here was exactly
    the one-fact-enumerated-twice defect: the two copies disagreed on 3 of 5
    probe pages (ar5iv mirrors, the old `math.GT/0309136` arXiv scheme, a DOI
    past the 4000-character window), and every disagreement lost the mirror
    deduplication this function exists for. Missing/empty means "no identifier
    was found in what was looked at", never "this work has no DOI".

    The DOI wins when a page carries both: it is the registered, version-free
    identifier, and the preprint's `arXiv:2401.01234v2` is not.
    """
    doi = (page.get("doi") or "").strip()
    if doi:
        return f"doi:{doi.lower()}"
    arxiv = (page.get("arxivId") or "").strip()
    if arxiv:
        return f"arXiv:{arxiv}"
    return None


def _sources(evidence: Iterable[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Group evidence into SOURCES: same registrable domain, or same paper id.

    Domain-first, with the paper id only ever MERGING two groups and never
    splitting one. The earlier version keyed each piece on `paperId or domain`,
    which silently did both: two pages on ONE domain, only one of them citing a
    DOI in its references, landed in different buckets and the site corroborated
    ITSELF — with a bibliography, the most ordinary thing on a web page. Merging
    can only ever LOWER the count, the same safe direction `domain_of` errs in;
    the direction that ships false knowledge is not reachable this way.
    """
    groups: list[tuple[set[str], list[dict[str, Any]]]] = []
    for e in evidence:
        keys = {"domain:" + e["domain"]}
        if e.get("paperId"):
            keys.add("paper:" + e["paperId"])
        members = [e]
        for g in [g for g in groups if g[0] & keys]:
            keys |= g[0]
            members += g[1]
            groups.remove(g)
        groups.append((keys, members))
    return [members for _, members in groups]


# ---------------------------------------------------------------------------
# The claim
# ---------------------------------------------------------------------------
def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _normalise(text: str) -> str:
    """Collapse whitespace for quote matching.

    Matching raw text would report a claim `stale` because a paragraph was
    re-wrapped or a template changed its indentation — a false staleness report
    is how people learn to ignore staleness reports. The words changing is the
    event we care about; the line breaks are not.
    """
    return " ".join(text.split())


@dataclass(frozen=True)
class Claim:
    """One thing the world says, and everything known about who says it.

    Frozen: every mutation below writes a new Claim and persists it, so a
    caller holding a Claim is holding a snapshot that cannot silently disagree
    with the row. Note what is NOT here: no `is_true`, and no stored verdict.
    `verdict` is computed from the evidence every single time.
    """

    id: str
    project_id: str
    text: str
    #: Evidence dicts: {url, finalUrl, domain, paperId, title, quote, sha256,
    #: fetchedAt, staleAt}. `staleAt` set means this source no longer carries
    #: its quote.
    sources: tuple[dict[str, Any], ...] = ()
    #: Sources saying the OPPOSITE. Kept forever, never netted off `sources`.
    contradictions: tuple[dict[str, Any], ...] = ()
    first_seen_at: str = ""
    #: None means NEVER CHECKED. Not 0, not "now" — absence is a real value
    #: here, and it is the difference between `unchecked` and `uncorroborated`.
    last_checked_at: Optional[str] = None

    @property
    def live_sources(self) -> tuple[dict[str, Any], ...]:
        """Sources that still contain their quote."""
        return tuple(s for s in self.sources if not s.get("staleAt"))

    @property
    def stale_sources(self) -> tuple[dict[str, Any], ...]:
        return tuple(s for s in self.sources if s.get("staleAt"))

    @property
    def live_contradictions(self) -> tuple[dict[str, Any], ...]:
        """Rebuttals that still contain their quote.

        `recheck` walks this bucket too, and its `staleAt` has to be read
        somewhere or it is a dead write: a rebuttal page that was retracted
        would otherwise condemn the claim forever, with `withheld()` printing
        "another source states the opposite" beside the evidence saying that
        source no longer says it. Staleness cuts both ways or it is not honest.
        """
        return tuple(c for c in self.contradictions if not c.get("staleAt"))

    @property
    def independent_sources(self) -> int:
        """How many DISTINCT sources still carry this — never how many URLs."""
        return len(_sources(self.live_sources))

    @property
    def verdict(self) -> str:
        """Derived, never stored. See the module docstring for the vocabulary."""
        # Order matters, and this order is the honesty. A contradiction is
        # checked FIRST and outranks any number of supporting sources: six
        # sources against one does not make the one disappear, it makes a
        # disagreement that a human has to look at.
        if self.live_contradictions:
            return CONTRADICTED
        if self.last_checked_at is None:
            return UNCHECKED
        if not self.live_sources:
            return STALE
        return CORROBORATED if self.independent_sources >= 2 else UNCORROBORATED


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------
def _row_to_claim(row) -> Claim:
    return Claim(
        id=row["id"],
        project_id=row["project_id"],
        text=row["text"],
        sources=tuple(json.loads(row["sources"])),
        contradictions=tuple(json.loads(row["contradictions"])),
        first_seen_at=row["first_seen_at"],
        last_checked_at=row["last_checked_at"],
    )


def _save(claim: Claim) -> Claim:
    with store.connect() as conn:
        if not conn.execute(
            "SELECT 1 FROM projects WHERE id = ?", (claim.project_id,)
        ).fetchone():
            # Same rule as `store.save_plan`: never invent the parent. A claim
            # filed against a stale id would conjure a workspace nobody made,
            # and the knowledge would be invisible in every UI.
            raise store.UnknownProject(claim.project_id)
        conn.execute(
            "INSERT INTO knowledge_claims "
            "(id, project_id, text, sources, contradictions, first_seen_at, last_checked_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) "
            # `text` is updated too. Omitting it persisted the OLD wording
            # beside the NEW page's quote whenever a claim_id was re-used — a
            # stored claim saying "quadratic" whose only evidence quotes a page
            # saying "linear", written by the module whose job is to refuse
            # fabricated citations. `_evidence`'s containment check cannot see
            # it: the quote really is in its page, it is the text that moved.
            "ON CONFLICT(id) DO UPDATE SET text = excluded.text, "
            "sources = excluded.sources, "
            "contradictions = excluded.contradictions, "
            # `add_claim` writes NULL here, so re-adding an id sends it back to
            # `unchecked` — correct, because it also replaced the evidence: the
            # checks that were counted were checks of other pages.
            "last_checked_at = excluded.last_checked_at",
            (
                claim.id,
                claim.project_id,
                claim.text,
                json.dumps(list(claim.sources)),
                json.dumps(list(claim.contradictions)),
                claim.first_seen_at,
                claim.last_checked_at,
            ),
        )
    return claim


def get_claim(claim_id: str) -> Optional[Claim]:
    with store.connect() as conn:
        row = conn.execute(
            "SELECT * FROM knowledge_claims WHERE id = ?", (claim_id,)
        ).fetchone()
    return _row_to_claim(row) if row else None


def list_claims(project_id: str) -> list[Claim]:
    """Every claim, whatever its verdict — the honest inventory.

    `for_context` is the filtered view; this is the one that still shows the
    contradicted and the stale, because "reported, not silently dropped" needs
    somewhere to be reported.
    """
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM knowledge_claims WHERE project_id = ? ORDER BY first_seen_at",
            (project_id,),
        ).fetchall()
    return [_row_to_claim(r) for r in rows]


# ---------------------------------------------------------------------------
# Building the base
# ---------------------------------------------------------------------------
def _evidence(page: dict[str, Any], quote: str) -> dict[str, Any]:
    """Turn a read page plus a quoted span into one piece of evidence.

    Refuses unless the quote is EXACTLY present in the page that is supposed to
    carry it. Without that check a claim can be attributed to a page that never
    said it, which is a fabricated citation — worse than no citation, because it
    survives review.
    """
    quote = (quote or "").strip()
    if not quote:
        raise ClaimRefused(
            "A claim with no quote cannot be re-checked by anyone. "
            "Pass the exact span of page text that carries it (quote=...)."
        )
    text = page.get("text") or ""
    if not text:
        raise ClaimRefused(
            "That page has no text, so nothing can be quoted from it. "
            "Read the page first and pass the result of the read "
            "({url, finalUrl, title, fetchedAt, sha256, text, ...})."
        )
    if _normalise(quote) not in _normalise(text):
        raise ClaimRefused(
            f"{quote[:80]!r} does not appear in {page.get('url')!r}. "
            "Quote the page's own words, or drop the claim."
        )
    if not page.get("sha256"):
        raise ClaimRefused(
            "That page has no sha256, so a later change to it would be "
            "undetectable and the claim could never be shown stale. "
            "Pass the page as the reader returned it."
        )
    # The FINAL url decides the domain: an aggregator that redirects to the
    # publisher is not a second, independent voice — the publisher is the
    # source, and two aggregators pointing at it are still one source.
    url = page.get("url") or ""
    final = page.get("finalUrl") or url
    return {
        "url": url,
        "finalUrl": final,
        "domain": domain_of(final),
        "paperId": paper_id(page),
        "title": page.get("title") or "",
        "quote": quote,
        "sha256": page["sha256"],
        "fetchedAt": page.get("fetchedAt") or _now(),
        "staleAt": None,
    }


def add_claim(project_id: str, text: str, page: dict[str, Any], quote: str,
              *, claim_id: Optional[str] = None) -> Claim:
    """Record one claim a page makes. It lands `unchecked` and stays there.

    Nothing about storing a claim verifies it. `last_checked_at` is left NULL
    so `for_context` will not hand it to the model until something has
    RE-DERIVED it — either another source carrying it (`corroborate`) or a
    re-read of this one that still finds the quote (`recheck`). The second of
    those is the weakest path in, and it does not pretend otherwise: one page
    read twice reaches context as `uncorroborated`, labelled
    `independentSources: 1`, which is exactly what it is. Scraping fills the
    base, it does not bless it.

    Re-using an existing `claim_id` REPLACES that claim: new wording, new
    evidence, and back to `unchecked`.
    """
    text = (text or "").strip()
    if not text:
        raise ClaimRefused("A claim needs its own wording. Pass the statement as text=...")
    claim = Claim(
        id=claim_id or f"claim-{uuid.uuid4().hex[:12]}",
        project_id=project_id,
        text=text,
        sources=(_evidence(page, quote),),
        first_seen_at=_now(),
        last_checked_at=None,
    )
    return _save(claim)


def _without(evidence: Iterable[dict[str, Any]], url: str) -> tuple[dict[str, Any], ...]:
    """Existing evidence minus the entry for `url` — re-reading one page replaces it."""
    return tuple(e for e in evidence if e["url"] != url and e["finalUrl"] != url)


def corroborate(claim: Claim, page: dict[str, Any], quote: str) -> Claim:
    """Record another page carrying this claim, and count the check.

    Adding a second page from the SAME registrable domain records the page and
    does NOT raise the independent count — the claim stays `uncorroborated`,
    truthfully, because one site agreeing with itself is one source.
    """
    new = _evidence(page, quote)
    sources = _without(claim.sources, new["url"]) + (new,)
    return _save(_replace(claim, sources=sources, last_checked_at=_now()))


def contradict(claim: Claim, page: dict[str, Any], quote: str) -> Claim:
    """Record a source saying the opposite. BOTH sides are kept, forever.

    This does not remove, outvote or downweight anything in `sources`; it makes
    the claim `contradicted` and withholds it from context until a person looks.
    There is deliberately no `resolve()`: resolution by count is how a majority
    of bad sources wins, and resolution by model is how it wins invisibly.
    """
    new = _evidence(page, quote)
    against = _without(claim.contradictions, new["url"]) + (new,)
    return _save(_replace(claim, contradictions=against, last_checked_at=_now()))


def recheck(claim: Claim, page: dict[str, Any]) -> Claim:
    """Re-derive this claim against a fresh read of one of its sources.

    The only question with an answer: does that page STILL contain the quote?
      - yes -> the evidence is refreshed (new sha256, new fetch time) and any
        earlier staleness on it is lifted, because it came back.
      - no  -> that source is marked stale and KEPT. It is not deleted: "we
        used to have a source for this and it changed" is the interesting
        fact, and deleting the row is how it becomes untraceable.
    A claim whose last live source goes stale reads `stale`, which
    `for_context` withholds — reported, not silently dropped, not silently kept.

    CONTRADICTIONS ARE RE-CHECKED THE SAME WAY. A rebuttal that loses its quote
    goes stale too and stops condemning the claim (`Claim.live_contradictions`),
    because "a source that no longer says it" is not a source saying it. The
    rebuttal itself is kept and still printed by `withheld()`, with its
    `staleAt`: retracted, not erased.
    """
    url = page.get("url") or ""
    final = page.get("finalUrl") or url
    matched = [
        (side, i, e)
        for side, bucket in (("sources", claim.sources), ("contradictions", claim.contradictions))
        for i, e in enumerate(bucket)
        if e["url"] in (url, final) or e["finalUrl"] in (url, final)
    ]
    if not matched:
        known = ", ".join(sorted({e["url"] for e in claim.sources})) or "(none)"
        raise ClaimRefused(
            f"{url!r} is not a source of claim {claim.id}, so re-reading it proves "
            f"nothing either way. Re-read one of the urls it rests on: {known}"
        )
    text = _normalise(page.get("text") or "")
    buckets = {"sources": list(claim.sources), "contradictions": list(claim.contradictions)}
    for side, i, evidence in matched:
        still_there = bool(text) and _normalise(evidence["quote"]) in text
        refreshed = dict(evidence)
        if still_there:
            refreshed["staleAt"] = None
            refreshed["sha256"] = page.get("sha256") or evidence["sha256"]
            refreshed["fetchedAt"] = page.get("fetchedAt") or _now()
        else:
            # The sha256 of the version that no longer has it, alongside the
            # original: "it changed, here is what it is now" beats "it changed".
            refreshed["staleAt"] = _now()
            refreshed["sha256Now"] = page.get("sha256")
        buckets[side][i] = refreshed
    return _save(
        _replace(
            claim,
            sources=tuple(buckets["sources"]),
            contradictions=tuple(buckets["contradictions"]),
            last_checked_at=_now(),
        )
    )


# ---------------------------------------------------------------------------
# What the agent is allowed to be told
# ---------------------------------------------------------------------------
def _age_days(when: Optional[str], now: Optional[datetime] = None) -> Optional[int]:
    """Whole days since `when`, or None if it never happened.

    None, NOT 0. A claim that has never been checked and a claim checked four
    minutes ago must not render as the same number.
    """
    if not when:
        return None
    try:
        then = datetime.fromisoformat(when)
    except ValueError:
        return None
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    return max(0, ((now or datetime.now(timezone.utc)) - then).days)


def for_context(project_id: str, *, now: Optional[datetime] = None) -> list[dict[str, Any]]:
    """The ONLY thing that may be pasted into a prompt as external knowledge.

    This is the safety-critical function in the module. An `unchecked` claim
    (fetched, never re-derived), a `contradicted` one (another source says the
    opposite) and a `stale` one (its quote is gone) are all WITHHELD — the
    filter is on the derived verdict, so a new verdict is withheld by default
    rather than admitted by default.

    What comes back is labelled, never bare: how many INDEPENDENT sources carry
    it and how long ago that was last checked, so the model is told the strength
    of what it is being told. A claim handed over without its source count reads
    exactly like a measurement, which is the confusion this whole module exists
    to prevent. Ordered strongest-first.

    `sourceDomains` holds DOMAINS, and only domains. It used to be filled with
    `_identity` values, so a DOI was handed to the model as a publisher. It can
    legitimately be LONGER than `independentSources`: one paper on two mirrors
    is two domains and one source, and that is the count, not the list, that
    says how much corroboration there is.
    """
    out = [
        {
            "claimId": c.id,
            "text": c.text,
            "verdict": c.verdict,
            "independentSources": c.independent_sources,
            "sourceDomains": sorted({s["domain"] for s in c.live_sources}),
            "lastCheckedAt": c.last_checked_at,
            "ageDays": _age_days(c.last_checked_at, now),
        }
        for c in list_claims(project_id)
        if c.verdict in CONTEXT_SAFE
    ]
    out.sort(key=lambda r: -r["independentSources"])
    return out


def withheld(project_id: str) -> list[dict[str, Any]]:
    """Claims `for_context` refused, and why — so nothing is dropped in silence.

    The counterpart to the filter above: a caller that shows the user their
    knowledge base can say "2 withheld: 1 contradicted, 1 stale" instead of
    quietly presenting a shorter list than the one that exists.
    """
    return [
        {
            "claimId": c.id,
            "text": c.text,
            "verdict": c.verdict,
            "reason": _WITHHELD_REASONS[c.verdict],
            # Both sides of a disagreement, in full. Summarising one of them
            # away is how a contradiction becomes a footnote.
            "quotes": [
                {"stance": stance, "url": e["url"], "quote": e["quote"], "staleAt": e["staleAt"]}
                for stance, bucket in (("for", c.sources), ("against", c.contradictions))
                for e in bucket
            ],
        }
        for c in list_claims(project_id)
        if c.verdict not in CONTEXT_SAFE
    ]


#: Why each withheld verdict is withheld, and what would change it. A refusal
#: the caller cannot act on is one they will route around.
_WITHHELD_REASONS = {
    UNCHECKED: "never re-derived since it was read; corroborate it from another "
               "site or re-read its source before using it",
    CONTRADICTED: "another source states the opposite; both quotes are recorded "
                  "and a person has to decide — this is not resolved by counting",
    STALE: "the page no longer contains the quote this rested on; find a live "
           "source or drop the claim",
}
