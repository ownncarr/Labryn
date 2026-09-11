"""The knowledge base's honesty properties, one assert each.

Every test here corresponds to a way a knowledge base fills with confident
nonsense: a claim nobody can re-check, a content farm agreeing with itself, a
disagreement resolved by counting, a quote that quietly stopped existing, and an
unverified sentence walking into the model's context as fact.

Each guard below was mutation-checked — the logic it watches was broken, the
test was seen to fail, and the logic was restored. Where that mutation is not
obvious the test docstring names it.
"""
import hashlib

import pytest

from app import store
from app.engines import acquire, knowledge as kb
from app.engines.knowledge import (
    CONTEXT_SAFE,
    CONTRADICTED,
    CORROBORATED,
    STALE,
    UNCHECKED,
    UNCORROBORATED,
    ClaimRefused,
)

PID = "proj-knowledge"


@pytest.fixture()
def db(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project(PID, name="knowledge")
    return PID


def _page(url, text, *, title="", final=None, fetched="2026-09-01T00:00:00+00:00"):
    """A read page, exactly as acquisition hands one over.

    The sha256 is computed FROM the text on purpose: a test that "changes the
    page" then cannot forget to change its hash, which is the one thing that
    would make staleness look detectable when it is not.

    `doi`/`arxivId` come from `acquire.identifiers_in`, called the way
    `acquire.read_page` calls it (url, final url, first 4000 chars). A literal
    here would let the knowledge half and the acquisition half drift apart in a
    test that kept passing — which is how the second, disagreeing extractor got
    in. This is the seam, so the fixture uses the seam.
    """
    return {
        "url": url,
        "finalUrl": final or url,
        "title": title,
        "fetchedAt": fetched,
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
        "text": text,
        "contentType": "text/html",
        "statusCode": 200,
        **acquire.identifiers_in(url, final or url, text[:4000]),
    }


SENTENCE = "Attention layers cost quadratic time in sequence length."
PAGE_TEXT = f"Intro paragraph.\n\n{SENTENCE}\n\nFurther reading."


# ---------------------------------------------------------------------------
# 1. A claim with no quote is not a claim
# ---------------------------------------------------------------------------
def test_a_claim_with_no_quote_is_refused(db):
    """'The page said so' cannot be re-checked by anyone, so it is not evidence."""
    page = _page("https://example.com/a", PAGE_TEXT)
    with pytest.raises(ClaimRefused) as e:
        kb.add_claim(db, "attention is quadratic", page, "")
    # A refusal that does not say what to do just gets retried with the same input.
    assert "quote" in str(e.value).lower()
    assert kb.list_claims(db) == []


def test_a_quote_the_page_does_not_contain_is_refused(db):
    """A fabricated citation survives review in a way a missing one does not."""
    page = _page("https://example.com/a", PAGE_TEXT)
    with pytest.raises(ClaimRefused):
        kb.add_claim(db, "attention is linear", page, "Attention layers cost linear time.")


def test_a_page_with_no_hash_is_refused(db):
    """Without the sha256 a later edit is undetectable and nothing can ever go stale."""
    page = _page("https://example.com/a", PAGE_TEXT)
    page["sha256"] = ""
    with pytest.raises(ClaimRefused):
        kb.add_claim(db, "attention is quadratic", page, SENTENCE)


def test_the_quote_and_the_hash_are_both_stored(db):
    """Staleness is DETECTABLE, not assumed — and this pair is what detects it."""
    page = _page("https://example.com/a", PAGE_TEXT)
    claim = kb.add_claim(db, "attention is quadratic", page, SENTENCE)
    stored = kb.get_claim(claim.id)
    assert stored.sources[0]["quote"] == SENTENCE
    assert stored.sources[0]["sha256"] == page["sha256"]


def test_a_re_wrapped_paragraph_is_not_a_changed_fact(db):
    """Quote matching normalises whitespace.

    Mutation: drop `_normalise` from `_evidence`'s containment check and this
    fails — every template change would otherwise read as the page rewording.
    """
    page = _page("https://example.com/a", "Attention layers cost\n   quadratic time in\nsequence length.")
    assert kb.add_claim(db, "quadratic", page, SENTENCE).sources[0]["quote"] == SENTENCE


# ---------------------------------------------------------------------------
# 2. Independence is by registrable domain
# ---------------------------------------------------------------------------
def test_two_urls_on_one_domain_corroborate_once(db):
    """A site agreeing with itself is ONE source. Counting URLs is how a content
    farm corroborates itself into the knowledge base."""
    claim = kb.add_claim(db, "quadratic", _page("https://farm.com/a", PAGE_TEXT), SENTENCE)
    claim = kb.corroborate(claim, _page("https://farm.com/b", PAGE_TEXT), SENTENCE)
    claim = kb.corroborate(claim, _page("https://blog.farm.com/c", PAGE_TEXT), SENTENCE)

    assert len(claim.sources) == 3, "every page is still recorded"
    assert claim.independent_sources == 1
    assert claim.verdict == UNCORROBORATED

    # And a genuinely different publisher does raise it.
    claim = kb.corroborate(claim, _page("https://other.org/x", PAGE_TEXT), SENTENCE)
    assert claim.independent_sources == 2
    assert claim.verdict == CORROBORATED


def test_bbc_co_uk_and_example_co_uk_are_different_sources(db):
    """The naive `split('.')[-2]` reads both as 'co' and merges the whole UK.

    Mutation: replace `domain_of`'s body with `host.split('.')[-2]` and this is
    the assert that fails.
    """
    assert kb.domain_of("https://news.bbc.co.uk/story") == "bbc.co.uk"
    assert kb.domain_of("https://www.example.co.uk/x") == "example.co.uk"
    assert kb.domain_of("https://news.bbc.co.uk/story") != kb.domain_of("https://www.example.co.uk/x")

    claim = kb.add_claim(db, "quadratic", _page("https://news.bbc.co.uk/s", PAGE_TEXT), SENTENCE)
    claim = kb.corroborate(claim, _page("https://www.example.co.uk/s", PAGE_TEXT), SENTENCE)
    assert claim.independent_sources == 2
    assert claim.verdict == CORROBORATED


def test_subdomains_of_one_site_are_one_source():
    assert kb.domain_of("https://a.b.example.com/x") == "example.com"
    assert kb.domain_of("https://example.com/x") == "example.com"


def test_a_redirect_credits_the_publisher_not_the_aggregator(db):
    """Two aggregators pointing at one publisher are still ONE source."""
    a = _page("https://aggregator-one.com/r?u=1", PAGE_TEXT, final="https://publisher.org/paper")
    b = _page("https://aggregator-two.com/r?u=2", PAGE_TEXT, final="https://publisher.org/paper2")
    claim = kb.corroborate(kb.add_claim(db, "quadratic", a, SENTENCE), b, SENTENCE)
    assert claim.independent_sources == 1


def test_the_same_paper_on_two_hosts_is_one_source(db):
    """A DOI is a stronger identity than a URL: the preprint mirror and the
    publisher's copy are the same source saying the same thing twice."""
    doi_text = f"{PAGE_TEXT}\n\ndoi:10.1234/abc.2024.99"
    claim = kb.add_claim(db, "quadratic", _page("https://journal.org/p", doi_text), SENTENCE)
    claim = kb.corroborate(claim, _page("https://mirror.net/p", doi_text), SENTENCE)
    assert claim.independent_sources == 1, "one paper, two hosts, not two sources"
    assert claim.verdict == UNCORROBORATED
    assert claim.sources[0]["paperId"] == "doi:10.1234/abc.2024.99"


def test_an_arxiv_id_is_recorded_from_the_url(db):
    page = _page("https://arxiv.org/abs/2401.01234", PAGE_TEXT)
    assert kb.add_claim(db, "quadratic", page, SENTENCE).sources[0]["paperId"] == "arXiv:2401.01234"


def test_a_bibliography_does_not_let_a_site_corroborate_itself(db):
    """TWO PAGES ON ONE DOMAIN ARE ONE SOURCE EVEN WHEN ONE OF THEM CITES A DOI.

    The identity used to be `paperId or domain` in a single set, so the page
    with a references section landed in a different bucket from its sibling and
    farm.com corroborated ITSELF — with a bibliography, the most ordinary thing
    on a web page. `test_two_urls_on_one_domain_corroborate_once` passed only
    because its pages carry no identifier, so the mixed case never ran.

    Mutation: give `_sources` one bucket per `e.get("paperId") or e["domain"]`
    and this reads independent_sources == 2, verdict `corroborated`.
    """
    plain = _page("https://farm.com/a", PAGE_TEXT)
    cites = _page("https://farm.com/b",
                  f"{PAGE_TEXT}\nReferences: Vaswani et al., doi:10.1234/attn.2017.1")
    assert cites["doi"], "the fixture has to actually carry an identifier"

    claim = kb.corroborate(kb.add_claim(db, "quadratic", plain, SENTENCE), cites, SENTENCE)
    assert claim.independent_sources == 1
    assert claim.verdict == UNCORROBORATED

    row = kb.for_context(db)[0]
    assert row["independentSources"] == 1
    # And the field called sourceDomains holds domains: it used to be filled
    # with identities, i.e. the model was told a DOI was a publisher.
    assert row["sourceDomains"] == ["farm.com"]


def test_one_preprint_on_two_mirrors_is_one_source(db):
    """arxiv.org and ar5iv.org carry the same paper; acquisition stamps the same
    `arxivId` on both. The old in-module regex only recognised arxiv.org, so the
    mirror had no id, and one preprint was sold as two independent voices.

    Mutation: make `paper_id` return None (or read a field acquisition does not
    write) and independent_sources reads 2.
    """
    a = _page("https://arxiv.org/abs/2401.01234", PAGE_TEXT)
    b = _page("https://ar5iv.org/abs/2401.01234", PAGE_TEXT)
    assert a["arxivId"] == b["arxivId"] == "2401.01234"

    claim = kb.corroborate(kb.add_claim(db, "quadratic", a, SENTENCE), b, SENTENCE)
    assert claim.independent_sources == 1, "one paper, two mirrors"
    assert claim.verdict == UNCORROBORATED
    # Two domains, one source: the COUNT is what says how much corroboration
    # there is, and it is allowed to be smaller than the list.
    row = kb.for_context(db)[0]
    assert row["independentSources"] == 1
    assert row["sourceDomains"] == ["ar5iv.org", "arxiv.org"]


def test_identifiers_are_read_from_the_seam_not_parsed_again(db):
    """DOI/arXiv extraction has ONE implementation, `acquire.identifiers_in`.

    The copy that lived here disagreed with it on 3 of 5 probe pages (ar5iv
    mirrors, the old `math.GT/0309136` scheme, a DOI past 4000 characters), and
    every disagreement invented independence. This fails mechanically if either
    half renames the fields, or if a second extractor reappears.
    """
    ids = acquire.identifiers_in("https://arxiv.org/abs/math.GT/0309136", "", "")
    assert set(ids) == {"doi", "arxivId"}, "the field names knowledge.paper_id reads"
    assert kb.paper_id({"url": "https://x.com/1", **ids}) == "arXiv:math.GT/0309136"

    assert kb.paper_id({"url": "https://arxiv.org/abs/2401.01234", "text": "doi:10.1/a"}) is None, \
        "nothing here re-parses; an unstamped page has no identifier"
    assert not [n for n in vars(kb) if n.startswith(("_DOI", "_ARXIV"))], \
        "a second extractor in this module is the copy that drifts"


# ---------------------------------------------------------------------------
# 3. A contradiction is recorded, never voted away
# ---------------------------------------------------------------------------
def test_a_contradiction_keeps_both_quotes_and_does_not_resolve_itself(db):
    """Three sources against one is not truth. Resolving by count is how a
    majority of bad sources wins.

    Mutation: move the `self.contradictions` branch below the source count in
    `Claim.verdict` and the last two asserts fail.
    """
    against_text = "In practice attention is linear in sequence length."
    against = "In practice attention is linear in sequence length."

    claim = kb.add_claim(db, "attention is quadratic", _page("https://a.com/1", PAGE_TEXT), SENTENCE)
    claim = kb.corroborate(claim, _page("https://b.com/1", PAGE_TEXT), SENTENCE)
    claim = kb.corroborate(claim, _page("https://c.com/1", PAGE_TEXT), SENTENCE)
    assert claim.verdict == CORROBORATED

    claim = kb.contradict(claim, _page("https://d.com/1", against_text), against)

    # Both sides survive, in full, with their own quotes.
    assert [s["quote"] for s in claim.sources] == [SENTENCE, SENTENCE, SENTENCE]
    assert [s["quote"] for s in claim.contradictions] == [against]
    # Three-to-one does NOT settle it.
    assert claim.verdict == CONTRADICTED
    assert kb.get_claim(claim.id).verdict == CONTRADICTED

    # There is no way to make it go away by counting: nothing in the module
    # resolves a contradiction, and the withheld report carries both stances.
    assert not hasattr(kb, "resolve")
    quotes = kb.withheld(db)[0]["quotes"]
    assert {q["stance"] for q in quotes} == {"for", "against"}


# ---------------------------------------------------------------------------
# 4. Re-checking is re-deriving
# ---------------------------------------------------------------------------
def test_a_changed_page_makes_a_claim_stale(db):
    """The source no longer contains the quote the claim rested on.

    Mutation: make `recheck` skip the `staleAt` assignment (or delete the
    source instead of marking it) and this fails.
    """
    page = _page("https://example.com/a", PAGE_TEXT)
    claim = kb.add_claim(db, "attention is quadratic", page, SENTENCE)

    rewritten = _page("https://example.com/a", "Intro paragraph.\n\nThe section was removed.")
    assert rewritten["sha256"] != page["sha256"]
    claim = kb.recheck(claim, rewritten)

    assert claim.verdict == STALE
    assert claim.live_sources == ()
    # The source is KEPT, with both hashes: "it changed, and here is what it is
    # now" beats deleting the row and losing that we ever had a source.
    assert len(claim.stale_sources) == 1
    assert claim.stale_sources[0]["quote"] == SENTENCE
    assert claim.stale_sources[0]["sha256"] == page["sha256"]
    assert claim.stale_sources[0]["sha256Now"] == rewritten["sha256"]
    # Reported, not silently dropped.
    assert [w["verdict"] for w in kb.withheld(db)] == [STALE]


def test_a_source_that_still_carries_its_quote_comes_back_fresh(db):
    page = _page("https://example.com/a", PAGE_TEXT)
    claim = kb.add_claim(db, "quadratic", page, SENTENCE)
    later = _page("https://example.com/a", PAGE_TEXT + "\nAn added footer.",
                  fetched="2026-09-09T00:00:00+00:00")
    claim = kb.recheck(claim, later)
    assert claim.verdict == UNCORROBORATED
    assert claim.sources[0]["staleAt"] is None
    assert claim.sources[0]["sha256"] == later["sha256"]


def test_one_stale_source_does_not_condemn_a_claim_another_still_carries(db):
    claim = kb.add_claim(db, "quadratic", _page("https://a.com/1", PAGE_TEXT), SENTENCE)
    claim = kb.corroborate(claim, _page("https://b.com/1", PAGE_TEXT), SENTENCE)
    claim = kb.recheck(claim, _page("https://a.com/1", "gone"))
    assert claim.verdict == UNCORROBORATED
    assert claim.independent_sources == 1


def test_a_retracted_rebuttal_stops_condemning_the_claim(db):
    """`recheck` walks the contradictions bucket too and writes `staleAt` there.

    Nothing read it: the verdict tested the raw tuple, so a rebuttal that had
    since vanished condemned the claim forever, and `withheld()` printed
    "another source states the opposite" directly beside evidence saying that
    source no longer says it. Staleness cuts both ways or it is not honest.

    Mutation: test `self.contradictions` instead of `self.live_contradictions`
    in `Claim.verdict` and the claim stays CONTRADICTED with no path back.
    """
    against = "In practice attention is linear in sequence length."
    claim = kb.add_claim(db, "quadratic", _page("https://a.com/1", PAGE_TEXT), SENTENCE)
    claim = kb.contradict(claim, _page("https://g.com/1", against), against)
    assert claim.verdict == CONTRADICTED

    claim = kb.recheck(claim, _page("https://g.com/1", "the rebuttal was retracted"))

    # KEPT and marked, never deleted: "we used to have a rebuttal and it went"
    # is the interesting fact.
    assert len(claim.contradictions) == 1
    assert claim.contradictions[0]["staleAt"]
    assert claim.live_contradictions == ()
    assert claim.verdict == UNCORROBORATED
    assert kb.get_claim(claim.id).verdict == UNCORROBORATED
    assert kb.withheld(db) == []
    assert [r["text"] for r in kb.for_context(db)] == ["quadratic"]


def test_re_using_a_claim_id_replaces_the_wording_it_is_stored_with(db):
    """A row saying "quadratic" whose only quote says "linear" is a fabricated
    citation — written by the module built to refuse them. `_evidence` cannot
    catch it: the quote IS in its page, it is the text that moved.

    Mutation: drop `text = excluded.text` from `_save`'s ON CONFLICT and the
    stored text stays 'attention is quadratic' beside the linear quote, and the
    returned Claim silently disagrees with its own row.
    """
    linear = "In practice attention is linear in sequence length."
    kb.add_claim(db, "attention is quadratic", _page("https://a.com/1", PAGE_TEXT),
                 SENTENCE, claim_id="c1")
    returned = kb.add_claim(db, "attention is linear", _page("https://b.com/1", linear),
                            linear, claim_id="c1")

    stored = kb.get_claim("c1")
    assert stored.text == returned.text == "attention is linear"
    assert stored.sources[0]["quote"] == returned.sources[0]["quote"] == linear
    # Replaced evidence means the checks that were counted were checks of other
    # pages, so it is honestly back to never-checked.
    assert stored.last_checked_at is None and stored.verdict == UNCHECKED
    assert len(kb.list_claims(db)) == 1


def test_rechecking_a_page_that_is_not_a_source_is_refused(db):
    """Re-reading an unrelated page proves nothing either way, so it must not
    be allowed to advance `last_checked_at`."""
    claim = kb.add_claim(db, "quadratic", _page("https://a.com/1", PAGE_TEXT), SENTENCE)
    with pytest.raises(ClaimRefused) as e:
        kb.recheck(claim, _page("https://unrelated.com/x", PAGE_TEXT))
    assert "https://a.com/1" in str(e.value), "a refusal has to say which url to re-read"
    assert kb.get_claim(claim.id).last_checked_at is None


# ---------------------------------------------------------------------------
# 5. What the agent is allowed to be told
# ---------------------------------------------------------------------------
def _one_of_each(db):
    """One claim per verdict, so the filter is exercised across the whole vocabulary."""
    unchecked = kb.add_claim(db, "never checked", _page("https://u.com/1", PAGE_TEXT), SENTENCE)

    single = kb.add_claim(db, "one source", _page("https://s.com/1", PAGE_TEXT), SENTENCE)
    single = kb.corroborate(single, _page("https://s.com/2", PAGE_TEXT), SENTENCE)

    many = kb.add_claim(db, "two sources", _page("https://m1.com/1", PAGE_TEXT), SENTENCE)
    many = kb.corroborate(many, _page("https://m2.org/1", PAGE_TEXT), SENTENCE)

    fought = kb.add_claim(db, "disputed", _page("https://f.com/1", PAGE_TEXT), SENTENCE)
    fought = kb.contradict(fought, _page("https://g.com/1", "It is linear."), "It is linear.")

    gone = kb.add_claim(db, "vanished", _page("https://v.com/1", PAGE_TEXT), SENTENCE)
    gone = kb.recheck(gone, _page("https://v.com/1", "nothing here"))

    return {c.verdict: c for c in (unchecked, single, many, fought, gone)}


def test_for_context_never_returns_an_unchecked_or_contradicted_claim(db):
    """The safety-critical one. An unverified sentence and a disputed one must
    never reach a prompt labelled as fact.

    Mutation: drop the `if c.verdict in CONTEXT_SAFE` filter and this fails on
    the first assert.
    """
    claims = _one_of_each(db)
    assert set(claims) == {UNCHECKED, UNCORROBORATED, CORROBORATED, CONTRADICTED, STALE}, \
        "the fixture must actually produce every verdict, or this guard is vacuous"

    texts = {row["text"] for row in kb.for_context(db)}
    assert "never checked" not in texts
    assert "disputed" not in texts
    assert "vanished" not in texts
    assert texts == {"one source", "two sources"}

    # Mechanically, not by re-listing: whatever is not CONTEXT_SAFE is out.
    returned = {row["verdict"] for row in kb.for_context(db)}
    assert returned <= set(CONTEXT_SAFE)
    withheld = {w["verdict"] for w in kb.withheld(db)}
    assert withheld == {UNCHECKED, CONTRADICTED, STALE}
    assert not returned & withheld


def test_everything_for_context_returns_carries_its_source_count_and_age(db):
    """A claim handed over bare reads exactly like a measurement."""
    _one_of_each(db)
    rows = kb.for_context(db)
    assert [r["independentSources"] for r in rows] == [2, 1], "strongest first"
    for row in rows:
        claim = kb.get_claim(row["claimId"])
        # Recomputed from the stored urls, not from whatever `for_context`
        # happened to put in the field — the previous assert compared the count
        # with the list it is built from, which no input could falsify.
        assert row["sourceDomains"] == sorted({kb.domain_of(s["finalUrl"])
                                               for s in claim.live_sources})
        assert 1 <= row["independentSources"] <= len(row["sourceDomains"])
        assert row["lastCheckedAt"] and row["ageDays"] == 0


def test_never_checked_is_not_zero_days_old(db):
    """Absence is a real value: 'not measured' must never render as a number."""
    claim = kb.add_claim(db, "never checked", _page("https://u.com/1", PAGE_TEXT), SENTENCE)
    assert claim.last_checked_at is None
    assert kb._age_days(claim.last_checked_at) is None
    # And an uncorroborated claim is NOT the same fact as an unchecked one.
    assert kb.corroborate(claim, _page("https://u.com/2", PAGE_TEXT), SENTENCE).verdict == UNCORROBORATED


def test_every_withheld_verdict_says_what_to_do_about_it(db):
    """A refusal the caller cannot act on is one they will route around.

    The `row["quotes"]` half of the old assert could not fail: `add_claim`
    always writes a source and nothing ever removes one, so no claim can reach
    here with an empty list. What is worth guarding is that the report shows
    BOTH stances of a disagreement and the evidence that went away.
    """
    _one_of_each(db)
    rows = {r["verdict"]: r for r in kb.withheld(db)}
    assert set(rows) == set(kb._WITHHELD_REASONS), "the fixture must reach every withheld verdict"
    for row in rows.values():
        assert len(row["reason"]) > 20

    # Summarising one side away is how a contradiction becomes a footnote.
    assert {q["stance"] for q in rows[CONTRADICTED]["quotes"]} == {"for", "against"}
    # And the stale one prints the quote that is gone, with when it went.
    assert [bool(q["staleAt"]) for q in rows[STALE]["quotes"]] == [True]


def test_every_verdict_is_either_context_safe_or_has_a_reason(db):
    """The vocabulary is written three times (the constants, CONTEXT_SAFE, and
    `_WITHHELD_REASONS`'s keys) and `withheld()` looks the third one up bare.

    A sixth verdict added without a reason line made `withheld()` raise KeyError
    — the reporting half failing on exactly the claim it exists to report.
    Mutation: add "disputed" to `VERDICTS` alone and this fails.
    """
    assert set(kb.VERDICTS) == set(CONTEXT_SAFE) | set(kb._WITHHELD_REASONS)
    assert not set(CONTEXT_SAFE) & set(kb._WITHHELD_REASONS)


# ---------------------------------------------------------------------------
# 6. Nothing is ever "true", and the verdict is derived
# ---------------------------------------------------------------------------
def test_the_store_holds_no_truth_flag_and_no_stored_verdict(db):
    """The verdict is computed from the evidence on every read.

    A stored verdict beside the evidence it summarises is the pair that drifts,
    and the copy being shown is always the stale one. Mutation: add a `verdict`
    or `is_true` column to `knowledge_claims` and this fails.
    """
    with store.connect() as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(knowledge_claims)")}
    assert cols == {"id", "project_id", "text", "sources", "contradictions",
                    "first_seen_at", "last_checked_at"}


def test_a_verdict_follows_the_evidence_even_when_the_row_was_written_earlier(db):
    """Written as `unchecked`; the same row reads `corroborated` once the
    evidence says so, with no migration and no update of a verdict column."""
    claim = kb.add_claim(db, "quadratic", _page("https://a.com/1", PAGE_TEXT), SENTENCE)
    assert kb.get_claim(claim.id).verdict == UNCHECKED
    kb.corroborate(claim, _page("https://b.org/1", PAGE_TEXT), SENTENCE)
    assert kb.get_claim(claim.id).verdict == CORROBORATED


# ---------------------------------------------------------------------------
# 7. The product's deletion promise
# ---------------------------------------------------------------------------
def test_deleting_a_project_deletes_its_claims(db):
    """The UI promises everything "will be permanently removed".

    Mutation: drop `ON DELETE CASCADE` from `knowledge_claims.project_id` and
    the claim outlives the workspace that scraped it.
    """
    kb.add_claim(db, "quadratic", _page("https://a.com/1", PAGE_TEXT), SENTENCE)
    store.upsert_project("other-proj", name="other")
    kb.add_claim("other-proj", "kept", _page("https://a.com/2", PAGE_TEXT), SENTENCE)

    assert store.delete_project(db) is True

    with store.connect() as conn:
        rows = conn.execute(
            "SELECT project_id FROM knowledge_claims"
        ).fetchall()
    assert [r["project_id"] for r in rows] == ["other-proj"]
    assert kb.list_claims(db) == []


def test_stats_counts_claims_because_it_reads_the_schema(db):
    """A hand-typed table list goes stale the first time a table is added — it
    already had, and a project's claims counted as zero everywhere stats() is
    shown.

    Mutation: type the table names back into `store.stats()` and the last
    assert fails the next time anyone adds a table, which is the point.
    """
    kb.add_claim(db, "quadratic", _page("https://a.com/1", PAGE_TEXT), SENTENCE)
    with store.connect() as conn:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )}
    stats = store.stats()
    assert stats["knowledge_claims"] == 1
    assert set(stats) == tables


def test_a_claim_cannot_conjure_the_workspace_it_belongs_to(db):
    """`save_plan`'s rule: the parent is never invented, or knowledge filed
    against a stale id becomes invisible in every UI."""
    with pytest.raises(store.UnknownProject):
        kb.add_claim("no-such-project", "quadratic", _page("https://a.com/1", PAGE_TEXT), SENTENCE)
