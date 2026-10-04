# ROADMAP: SCOUT AND FORGE — acquisition and dataset construction

**NOT BEING BUILT NOW.** The user supplied this direction on 2026-10-04 with the
instruction "line this up, we build this later". It is recorded here so the work
in flight does not foreclose it, and so the next person asking "what comes after
the deliverable milestone" has the answer in the repository rather than in a
chat log.

Current work remains `MILESTONE_DEFENSIBLE_DELIVERABLE_V1.md`. Nothing below is
scheduled.

---

## THE SHAPE: two engines, not one crawler

**Scout** discovers, maps, reads and retrieves. **Forge** turns heterogeneous
retrieved material into research-grade datasets.

The separation is the point. A generic crawler is a crowded commodity —
Firecrawl, Crawl4AI and Bright Data already cover autonomous navigation,
adaptive link selection, JS rendering, proxy infrastructure and document
parsing. "Labrynn has a powerful crawler" is not a position. **"Tell Labrynn
the dataset you need and every value traces back to evidence" is.**

## SCOUT — acquisition against an objective, not against infinity

Not given "crawl this URL". Given a research objective, and it produces an
acquisition plan: what is needed, where it might be, what counts as evidence.

**Escalating acquisition modes, cheapest first:**

    L0 discovery   search, sitemaps, robots metadata, public APIs, feeds,
                   dataset catalogs, scholarly indexes
    L1 surface     HTTP -> HTML -> text. No browser.
    L2 structural  DOM, JSON-LD, microdata, tables, embedded structured data
    L3 rendered    Chromium/Playwright only when JS actually matters:
                   pagination, lazy load, accordions, linked downloads
    L4 visual      DOM + accessibility tree + layout + screenshot together,
                   to recover semantics a class-mangled DOM destroyed
                   (`<div class="xJ3-19a">19.4</div>` sitting under a heading
                   that reads "Operating margin (%)")

**It crawls toward evidence completeness, not toward link exhaustion.** It holds
a required-evidence map — every period, entity or field the objective demands —
and its next action is "find authoritative evidence for the 2024 Q4 cell", never
"follow the next link". Adaptive crawlers already score coverage and saturation;
the Labrynn-specific push is tying that to the *investigation's* evidence
requirements.

**Source hierarchy, and it is a two-part permission.** Primary (filings,
government datasets, official reports, papers) over authoritative secondary
(institutional reports, major databases) over secondary (news, trade press) over
discovery-only (blogs, aggregators, forums, snippets). A weak source may help
Scout FIND an answer while being barred from SUPPORTING it — which is the same
distinction the gate already draws between a lead and a citation.

**Access policy, stated honestly.** The goal is high-resilience public-web
acquisition: caching, throttling, backoff, session persistence, source-specific
adapters, switching between permitted methods. Not "never get blocked", which
nothing can promise, and not defeating sites that explicitly refuse automated
access. Where difficult public sites matter, integrate a specialist provider
rather than rebuilding proxy and browser infrastructure. **The moat is not proxy
rotation.**

## FORGE — the harder and more valuable half

Scout finds information; Forge builds the dataset. Given a swamp of filings,
presentations, CSVs, PDFs, HTML tables and APIs, it must produce a clean
relation.

    extract -> schema inference -> entity resolution -> unit normalisation ->
    temporal alignment -> dedupe -> join -> conflict detection -> validation ->
    provenance

**Entity resolution is the core difficulty** and needs an entity graph, not
string matching. `International Business Machines Corporation` / `IBM Corp.` /
`NYSE: IBM` are one entity; `Alphabet Inc.` / `Google LLC` / `GOOG` / `GOOGL`
are related and *not* interchangeable in every context. A false join is worse
than a missing row.

**Every cell carries its own provenance** — value, unit, entity, period, source,
location within the source (page, table, row), retrieval date, the
transformation applied ("17.4 billion" -> 17400000000), corroboration count and
conflicts. A user clicks a cell and asks where the number came from, and Labrynn
opens the evidence.

This is the direct continuation of the principle already at the centre of the
product: **every figure traces back to something measured.** The existing
`ClaimVerdict` / `supporting_ref` / grounding machinery is the same idea at
claim granularity; this is it at cell granularity.

**Conflicts are investigated, never averaged.** Three sources reporting 13,420 /
14,100 / 13,875 employees is not a number to pick between — it is a question:
different dates, different entity definitions, full-time versus total,
subsidiaries in or out, one source stale. The useful output is "13,875 as of
2025-12-31; 14,100 is June 2026; 13,420 excludes subsidiaries." That moves the
product from scraping to **research data adjudication**, which is Labrynn's
actual territory.

**Look for the dataset before building it.** Asked for county-level US cancer
incidence, Scout should first search government portals, academic repositories,
data catalogs, papers and their supplementary material, GitHub, Zenodo,
Figshare and APIs — then Forge reconciles the two or three that exist rather
than crawling five thousand pages. Merging three partial public datasets
correctly is more valuable than crawling, and far cheaper.

## THE DATASET CONTRACT — the piece that makes it testable

Before acquisition, a contract: objective, unit of observation, population,
period, required fields, preferred sources, minimum coverage, conflict policy,
missing-value policy, provenance requirement.

This is the same move `ObjectiveContract` already makes for a single analysis —
a declared, checkable statement of what the run owes — and it is why Scout has a
stopping condition at all. Without it the crawler wanders.

## PERSISTENCE: the pipeline story

After a dataset is built, "convert to pipeline" keeps the discovery strategy,
source registry, extraction rules, schema, entity graph, transformations, join
strategy, validation rules and provenance. Three months later "update dataset"
re-crawls only what changed, extracts new records, reconciles, validates, and
produces v2 — eventually standing as "keep this dataset current".

## THE DIVISION OF LABOUR, which is already the house rule

Deterministic engines do DOM parsing, table and PDF extraction, schema and type
inference, units, joins, hashing, dedupe, statistics, validation and provenance.
The model decides only the ambiguous things: which source to search next,
whether two fields mean the same thing, why values conflict, whether evidence is
relevant, whether enough has been collected.

> The LLM proposes. The runtime executes. The evidence decides.

## COMPETITIVE READ, as given

    generic crawler / browser agent          crowded
    "crawl a site, return structured JSON"   commodity
    objective-aware research crawler         emerging, room to differentiate
    autonomous multi-source dataset build    more interesting
    EVIDENCE-NATIVE dataset construction     the direction to investigate hardest

Not `row -> source URL`, but **cell/claim -> exact source -> transformation ->
confidence -> conflicts -> validation**, feeding the verification layer that
already exists.

## WHAT THIS IMPLIES FOR WORK IN FLIGHT

Recorded so today's decisions do not foreclose tomorrow's:

* The run graph's evidence model is cell-granular in the limit. Anything that
  hard-codes "one figure, one supporting ref" will need widening, not replacing.
* `fetch_source`, `open_page`, `read_page`, `fetch_api` and `web_search` are
  Scout's L0-L2 in embryo. They are currently flat tools with no acquisition
  plan above them and no source hierarchy beneath them.
* `ObjectiveContract` is the dataset contract's ancestor; a second contract type
  should extend that vocabulary rather than start a rival one. One notion, one
  place.
* Conflict adjudication already exists for claims (`antihallucination`,
  `ClaimVerdict`). Forge's conflict investigation is the same engine over source
  values, and should not become a second implementation.
