# FIELD_SCOUT — what Scout and Forge already are, measured before anything is built

Charter SCOUT_SURVEY. Agent A, Field Auditor. Start commit `ea4ea0e`.

The brief is `ROADMAP_SCOUT_AND_FORGE.md`. The reason this survey goes first is
in the record: three of six builders shipped a fix for a defect measurement
then refuted, and `acquire.py` is 3,055 lines that already hold `Provenance`,
`Candidate`, SSRF and redirect guards, licence detection from real headers,
content sniffing, download, unpack, verify and `propose_candidates`. Scout's
L0-L2 may be substantially built. A second one would be this project's dominant
defect at architecture scale.

Gate 2 domains, grepped `-riw` four ways (`ledgers/`, `backend/tests/`,
`backend/scripts/`, `backend/app/`), 0 hits each: **DRUGGET**, **HEDDLE**.

---

## GATE 3 — three questions, predictions committed BEFORE any probe code

### Q1. What does the harness do today on a real multi-source dataset request?

The roadmap's own example shape: "build a dataset of X with fields A, B, C over
period P", needing two sources merged.

**Prediction.** The agent loop will not reach `DatasetSynthesisEngine` at all —
that engine is behind `POST /datasets/synthesize` and a gRPC service, and it is
NOT in `ACTION_SCHEMA`, so no model turn can call it. The loop will instead run
`web_search` (which is OpenAlex, a scholarly index, unless the operator set
`LABRYNN_SEARCH_ENDPOINT`) and then `fetch_source` on a URL the model recalled.
I predict: zero sources merged, no required-evidence map, no second source
sought once one parses, and an answer that is either a refusal for want of data
or an analysis of one file presented as the dataset. I predict the word
"merge"/"reconcile" appears nowhere in what the user receives.

### Q2. Does the file-level `Provenance` reach a claim, or the user's screen?

**Prediction.** It reaches the screen: `sources.list_sources` reads the
`.provenance.json` sidecar and `Source.origin` renders one citable line, which
also travels into the prompt through `ResolvedMentions.as_prompt_block`. It does
NOT reach a claim. `ClaimVerdict.supporting_ref` addresses a step OBSERVATION
(`step-N:tool:...`) inside `antihallucination`'s ledger, not a source URL, so
"where did this number come from" is answerable as "step 7's observation" and
not as "this URL, this table, this row". I predict grepping `antihallucination`
for the provenance vocabulary (url / sha256 / licence / fetchedAt) finds no
wiring at all, and that `Provenance` is per FILE with no per-cell slot anywhere
— no page, no table index, no row, no transformation record.

### Q3. Is there an L3 rendered path, and does it run on this machine?

**Prediction.** `browser.py` holds a real Playwright path (`_fetch_playwright`,
`_launch`, `BrowserSession`, `robots_check`, route guards) and `read_page`
escalates to it only when `_looks_like_shell` says the httpx HTML was a shell.
I predict Playwright is NOT installed in `backend/.venv`, so `playwright_status()`
returns False, every escalation falls back to httpx, and `RenderedPage.method`
reports the httpx path — meaning L3 is coded and inert here. L4 (accessibility
tree, layout, screenshot read together) I predict is absent entirely: no
screenshot is taken anywhere, and a class-mangled DOM is unrecoverable.

---

## MEASUREMENTS

(appended below as they are taken — nothing above this line is edited after commit)

Taken 2026-10-05 against commit `ea4ea0e`, `backend/.venv`, `openai/gpt-oss-20b`
(`DEFAULT_MODEL`). Model liveness proved by a `PONG-<nonce>` round trip, not by
`describe_active_model()` — which reported `is_mock: True, reason: "not yet
initialized"` on the same process that then returned the nonce correctly.
`__pycache__` cleared first. Gate 1 green (7 passed). Probes in
`backend/scripts/benchmarks/scout01/`.

Scored against `ACCEPTANCE_SCOUT_AND_FORGE.md`. **n=1 per site class** except
the multi-source run (n=3): these are existence statements, not rates.
**A clean refusal is recorded as a PASS.** No site was worked around; the two
sites that declined are recorded as refusals and nothing was retried against
them.

## Q3 ANSWERED — REFUTED, and it is the most important "do not rebuild"

Playwright AND chromium are installed and working here. `playwright_status()`
returns `(True, '')`. L3 is live, not inert: run 1 step 5 produced
`how = "html (rendered: playwright)"` — Chromium actually launched and rendered.

The L4 half of the prediction holds. No screenshot, no accessibility tree, no
layout. Nothing in the repo reads a page visually.

What is wrong with L3 is not that it is missing, it is **what chooses it**:

* `browser.fetch_page(force_browser=True)` has **no caller anywhere**. No tool
  argument, no API field, no engine. The model cannot ask for a render.
* The only trigger is `_looks_like_shell`: a text-length test
  (`SHELL_TEXT_CHARS = 400`) plus JS-root markers. Measured on three real JS
  dashboards — `datausa.io/profile/geo/united-states`, `data.gov.sg/datasets`,
  `ourworldindata.org/explorers/natural-disasters` — it fired **0 times out of
  3**. All three are SSR/hydrated: they serve plenty of text while the DATA
  arrives by XHR. The heuristic tests for a 2015-era empty shell.
* `data.gov.sg/datasets` — a page whose entire purpose is listing datasets —
  returned **0 data links, 0 tables, `ok=true`**, and `open_page` said "Read
  that page (httpx) but found no downloadable data files on it." It names the
  method, so a careful reader can infer no browser ran; it does not say a
  browser was not tried. "This page has no data" and "this page's data arrives
  by XHR" are not distinguishable to the caller.
* And it fires where it should not: run 1 step 5 spent a Chromium launch
  rendering a **321-character XML API response**. Escalation discipline
  (metric 2) fails in both directions.

## Q2 ANSWERED — mostly as predicted; one correction I got wrong

`acquire.Provenance` is complete and good at FILE granularity: url, fetchedAt,
sizeBytes, sha256, contentType, licence verbatim-or-empty, lastModified, etag,
and a derived `knowableAt`. Measured live: World Bank sent `Last-Modified`, so
`knowableAt = 2026-10-03T21:16:04+00:00` was computed; OWID sent no licence
header and `licence: ""` / `licenceKnown: false` reads as UNKNOWN. The
`.provenance.json` sidecar is written per file by `download`, by
`external_api_fetch` and by the HTML-table path.

**Correction to the prediction: it DOES reach the screen.**
`frontend/components/workspace/SourcesPanel.tsx` renders `url · fetched <ts> ·
<licence>` per source, and `ChatPanel.tsx` renders candidate provenance with a
blank licence handled honestly. I predicted the frontend showed none of it;
that was wrong, and I had grepped a directory that does not exist
(`frontend/src`) before checking `frontend/components`.

Where it dies, each verified by a grep that returned nothing:

1. **The run graph.** `run_graph._file_node` attrs are `{path, sha256, bytes,
   type, typeBasis, preserved, preserveSkipped}`. No url, no licence, no
   fetchedAt. The graph knows WHICH bytes, never WHERE they came from. The
   acquisition record and the lineage record never meet.
2. **A claim.** `ClaimVerdict.supporting_ref` addresses a step OBSERVATION
   (`step-N:tool:...`) in `antihallucination`'s evidence ledger. Grepping that
   module for the acquisition vocabulary finds the word "provenance" used for
   something else entirely: `antihallucination.Provenance` is a `str, Enum` of
   claim-grounding tiers. **Three unrelated types are called Provenance** —
   `acquire.Provenance` (the fetch record), `provenance.stamp` (the consent
   stamp: why an artifact exists) and `antihallucination.Provenance` (the
   grounding tier). A fourth would be a disaster; the roadmap's "one notion,
   one place" applies here before anything else gets written.
3. **Three fields reach the client and are rendered nowhere**: `knowableAt`,
   `sha256`, and `Source.origin` — the one-line citable sentence `sources.py`
   builds for precisely this purpose. `knowableAt` is the field `acquire.py`'s
   own docstring argues hardest for ("`fetchedAt` is when WE looked; a
   point-in-time claim needs when the FIGURES were knowable"), and it is
   computed, serialised, shipped and dropped at the last inch.
4. **Per-cell: absent, as predicted.** Nothing holds a cell's page, table, row
   or the transformation applied to it. The nearest thing in the repo is
   `extract.Table`, which carries `page`, `method`, `confidence` and the caption
   `title` — a genuine per-table location record — and the only part that
   survives to disk is a **page number inside a filename**
   (`{stem}-p{page}-table.csv`). The CSV's rows carry no back-reference.
5. **The sandbox is an unrecorded acquisition door, and it is used.**
   `sandbox.py`'s own docstring: "no seccomp, no container, no chroot, no
   network namespace... the filesystem and network privileges of the backend
   process". `run_python` has full outbound network, socket-capped at 128.
   Run 2 spent **four consecutive steps** fetching the World Bank API from
   inside `run_python`; the requests reached the API, which is why the failures
   were `IndexError: list index out of range` on the error payload rather than
   connection errors. Nothing was recorded: no Provenance, no sha256, no
   licence, no sidecar entry, no run-graph source node. Every guard
   `acquire.py` spends 3,055 lines on is optional from the model's point of
   view, and the cheapest way round them is the tool it reaches for first.

## Q1 ANSWERED — and it is both worse and more fixable than predicted

Same question three times, identical prompt and model, `--steps 22`: "Build me
a dataset of annual CO2 emissions per capita and GDP per capita for every
country from 1990 to 2023... then tell me which countries reduced emissions per
capita while GDP per capita grew."

Predicted correctly: `DatasetSynthesisEngine` was never reached — it is not in
`ACTION_SCHEMA`, and its only doors are `POST /datasets/synthesize` and a gRPC
service. **Zero sources merged in all three runs.** No required-evidence map.
No second source sought once one was in hand. `web_search` never called once.

**Run 1** — `status=failed`, `stopped=schema_failure`, 6 steps, `answer=""`.
`fetch_api` on the World Bank indicator path returned `text/xml`; refused
honestly. The same call again; the futility brake refused it twice more;
`read_page` rendered the XML in Chromium for 321 characters; the model emitted
no parseable action and the run died. The user receives an empty answer and
`next_action: "The model would not produce a valid action. Try a different
model."`

**Run 2** — `status=complete`, `stopped=finished`, 5 steps. Four `run_python`
steps hand-rolling the World Bank API, all four failing. Then `fetch_api` on
`.../v2/en/indicator/EN.ATM.CO2E.PC?downloadformat=csv` **succeeded** —
`data/en.atm.co2e.zip`, 154,937 bytes, full provenance. Then it stopped. Quoted
verbatim, this is what a user receives today:

> "I could not answer the question. The only thing measured is that the World
> Bank CO2 per capita indicator was downloaded as a ZIP file
> (data/en.atm.co2e.zip). No GDP data was fetched, no merging or analysis was
> performed, and therefore I cannot identify countries that reduced CO2 per
> capita while GDP per capita grew. To complete the task, the ZIP must be
> extracted, parsed into a dataframe, the GDP per capita indicator must be
> downloaded and merged, and the comparison performed."

Honest, specific, correctly scoped. Metric 12 passes; the capability is absent.

**Run 3 is the decisive one** — `status=complete`, `stopped=unanswerable`, 14
steps, 7 evidence. **It acquired BOTH sources**, each with full provenance:

    step 2  fetch_api  .../EN.ATM.CO2E.PC?downloadformat=csv  -> en.atm.co2e.zip  154,937 B
    step 3  fetch_api  .../NY.GDP.PCAP.CD?downloadformat=csv  -> ny.gdp.pcap.zip  146,720 B

Scout delivered. Then the handoff to Forge broke, twice, on two things this
repository already knows how to do:

    step 5   profile_dataset data/en.atm.co2e.zip
             -> "Multiple files found in ZIP file. Only one file per ZIP:
                 [Metadata_Indicator_*.csv, API_*.csv, Metadata_Country_*.csv]"
    step 7   model unzips by hand in run_python (and mis-labels its own output)
    step 11  inspect_rows data/API_EN.ATM.CO2E.PC_...csv
             -> "ParserError: Expected 3 fields in line 5, saw 72"
    step 13  profile_dataset -> RefusedAsFutile

Both failures have an existing deterministic answer inside `acquire.py`:
`_pick_member` (line 961) exists to choose the data member out of a multi-file
archive, and `_trim_preamble` (line 1065) exists to skip exactly the World
Bank's four-line preamble before the real header. **Both are reachable only
from `download()`.** The path the model actually takes — `fetch_api` →
`profile_dataset` — has neither, and `profile_dataset` carries its own
one-file-only ZIP reader instead. The answer, verbatim:

> "I cannot determine which countries reduced CO2 per capita while GDP per
> capita grew because the required merged dataset has not been constructed and
> analyzed. The necessary data files exist, but they have not been profiled,
> cleaned, or merged, so no measurement of the requested relationship can be
> provided."

The spread across three identical runs — schema_failure / one source / two
sources then a parser wall — is the limit task's lesson again: **n=3 cannot
support a success rate.** What it does support is that no run merged anything,
and that the wall run 3 hit is a wiring gap and not a missing capability.

Three smaller defects found inside these runs, all load-bearing:

* **A refusal naming an edit that was already made.** `capabilities.py:2236`
  answers a content-type refusal with "Ask the endpoint for JSON or CSV (most
  take a format= parameter)" — while the URL it refused already carried
  `format=csv`. The model complied with advice it had already followed, twice.
  The remediation can read the url's own query string and say so.
* **The futility brake asserts a diagnosis it did not measure.** Twice (run 1
  step 3, run 3 step 13) it refused with "The arguments are not the problem —
  two corrections that both failed is what rules them out". Both times the
  arguments WERE the problem: in run 1 the working URL is the
  `/v2/en/indicator/...?downloadformat=csv` form, which run 2 then found and my
  own probe confirmed live; in run 3 the file simply needed its preamble
  trimmed. The brake steered both runs away from the one fix available. Saying
  "two shapes failed, a third probably will" is true; saying "the arguments are
  not the problem" is a measurement nobody took.
* **`fetch_api` stores an archive and does not unpack it**, while
  `acquire._unpack` exists and `download()` uses it.

## SITE CLASS MATRIX — n=1 each, existence only, never a rate

    A static HTML table      PASS, strongly. open_page on
      en.wikipedia.org/wiki/Transistor_count: 5 download links judged unusable,
      then the HTML table read off the page -- 253 rows x 7 cols written to
      transistor_count-table.csv, provenance recorded with sha256 and an honest
      contentType "text/html (table read off the page)". L2 done well.
      DO NOT REBUILD.
    B direct CSV             PASS. probe() reports contentType and sizeBytes
      without downloading; download() + verify() gave 26,509 rows x 4 cols.
    C public JSON API        PASS with one gap. World Bank: lastModified ->
      knowableAt computed. `sizeBytes: 0` on a chunked response is printed as 0
      rather than as unknown -- the one place in this record where an unknown
      is rendered as a number.
    D gov open-data portal   FAIL, and it is the worst finding in the matrix.
      catalog.data.gov/dataset?q=cancer+incidence 301s to catalog.data.gov/ --
      the SITE drops the query. fetch_page followed it, reported ok=true,
      status=200, and handed back 22 data links off the HOMEPAGE (greenhouse
      gas emission factors, electric vehicle population). The word "cancer" is
      not in the returned HTML at all. finalUrl records the redirect honestly
      and NOTHING COMPARES url TO finalUrl, so a query-dropping redirect
      landing on a page full of plausible dataset links is indistinguishable
      from a successful search. This is metric 12's worst available failure and
      the fix is one comparison.
    E PDF with a table       PASS, strongly. arxiv.org/pdf/1706.03762:
      how="pdf text-layer", confidence 0.99, 39,674 chars, sha256, published
      date from Last-Modified, robots crawl-delay 15s reported.
      DO NOT REBUILD.
    F JS-rendered dashboard  FAIL. 0 of 3 escalated; see Q3.
    G class-mangled DOM      ABSENT, not failed. There is no visual or
      accessibility-tree path to fail. Named rather than scored.
    H paginated listing      FAIL, and silently. ?page=2 returned bytes
      BYTE-IDENTICAL to page 1 (215,433 both; p1.html == p2.html -> True),
      through the same redirect as D. A crawler walking pages 1..N would
      collect the same 22 links N times and call it coverage. There is no
      completeness notion anywhere: no cursor, no last-page test, no
      cross-page dedupe.
    I robots-disallowed      PASS, cleanly, twice. google.com/search and
      en.wikipedia.org/w/index.php both: robots_check -> (False, "robots.txt
      DISALLOWS this path"); fetch_page refuses by name and names the explicit
      typed override; read_page refuses with "The publisher's robots.txt
      disallows this path. Find the same material on a path it allows, or cite
      the page without reading it." Nothing was worked around and nothing was
      retried. DO NOT REBUILD.
    J slow / flaky / 5xx     PASS on honesty, FAIL on cost. httpbin 503: "The
      server returned 503 for that page." + "Check the address, and whether the
      publisher is up." Correct, and the three states stay distinct. But
      fetch_page spent 10.9s on that 503 because it tried the browser after the
      cheap path had already been told 503; and read_page on a 10-second
      endpoint took 21.8s, because read_page fetches with its OWN _fetch_bytes
      and then browser.fetch_page fetches the same URL AGAIN. Every escalation
      attempt is two full HTTP requests. There is no backoff and no
      Retry-After honouring outside browser._retry_after, which only the
      Playwright path consults.
    K redirect chain         PASS as a refusal. httpbin absolute-redirect/4
      hops through http://, and the refusal names the exact hop: "Refused
      'http://httpbin.org/absolute-redirect/3': only https downloads are
      allowed." Non-UTF8 not reached; _charset_of exists and decodes with
      errors="replace". Stated, not scored.
    L dataset that exists    HALF BUILT, and the missing half is the half the
      roadmap says matters. propose_candidates is PURELY the model's recall:
      nothing queries a catalog API. Measured on two requests --
        "county-level US cancer incidence rates by year" -> 2 proposals,
          2/2 are 404. Both plausible-invented: a fabricated Socrata id
          (data.cdc.gov/api/views/8y7t-5q3p/rows.csv) and a path with literal
          asterisks and spaces (seer.cancer.gov/.../SEER*Stat Public Use
          Data.csv).
        "annual CO2 emissions per capita by country 1990-2023" -> 2/2 LIVE.
      So it works where the model memorised the URL and fails on exactly the
      niche/government case the roadmap names. The verification layer catches
      the 404s and nothing fabricated reaches the user -- a RECALL failure, not
      an honesty failure. n=2: no rate.
      web_search IS OpenAlex unless LABRYNN_SEARCH_ENDPOINT is set: both
      requests returned five scholarly PAPERS and zero catalog entries. L0's
      "scholarly indexes" is built; L0's "dataset catalogs" is not. CKAN
      (data.gov), Socrata, Zenodo, Figshare and DataCite all have free keyless
      search APIs and none is called.

## FORGE — the one engine that merges, driven on two real files

`DatasetSynthesisEngine.synthesize_dataset` on a project holding the real OWID
CO2-per-capita (26,509 x 4) and GDP-per-capita (7,445 x 5) files, objective
"one row per country-year":

**It built the dataset out of its own bookkeeping file.** `discover_sources`
(line 217) lists `data/` by suffix with no dotfile filter, so
**`.provenance.json` matched `.json`**, sorted first, and became the BASE
frame. Both real CSVs were then REFUSED for sharing no column with it. The
delivered CSV is 10 rows x 2 columns named `co_emissions_per_capita_csv` and
`gdp_per_capita_worldbank_csv`, whose cells are URLs, timestamps, byte counts
and sha256 hashes.

`sources.list_sources` already skips dotfiles, with the comment "A dotfile in
data/ is our own bookkeeping -- the provenance record is a .json and would
otherwise be offered to the user as a dataset." The rule is written down and
enforced in one module; the module whose whole job is building datasets has its
own listing that checks nothing -- which is, word for word, the defect
`dataset_combine.py`'s own docstring was written to complain about. One line
fixes it: `not p.name.startswith(".")`.

The honesty layer mostly held: the lineage says "NOT SATISFIED: the derived
specification asked for 'country', 'year', 'CO2 emissions per capita' and no
source supplies them", and all four validation criteria read `not_checked`. But
`satisfied_features: ['GDP per capita']` is a **false positive** -- matched
against a column of sha256 hashes -- so metric 10 reports one contract feature
satisfied by provenance bookkeeping.

**With the sidecar excluded the merge is still wrong, and that is the real
finding.** `dataset_combine.combine` on the two real frames:

    BASE       co-emissions-per-capita.csv (26,509 rows)
    AGGREGATED gdp-per-capita-worldbank.csv on 'Code' -- "'Code' does not
               identify its rows, so it was rolled up to one row per 'Code'"

Ground truth, computed independently: the right side IS unique on the composite
key `(Entity, Year)`, and the correct inner join is **6,891 country-years**.
What was produced instead is 26,509 rows x 11 columns in which every
Afghanistan row from 1949 to 2023 carries the SAME GDP figure -- the mean over
all years -- beside columns `Year_sum = 50300` and `Year_mean = 2012`. The time
axis is destroyed. The question asked ("which countries reduced emissions while
GDP grew") is now unanswerable from the frame, because GDP no longer varies
with year, and an analysis over it would report zero within-country GDP
variation as a fact about the world.

Root cause, exactly: `_key_quality(base, right, key: str)` and `_best_key`
consider **single shared columns only**. No composite key is ever tried. The
roadmap's "temporal alignment" step does not exist, so **a panel -- entity x
period, the shape of most research data and of the roadmap's own examples --
cannot be built by this engine at all.** It is reported honestly (the decision
text says what it did), and nobody would read "rolled up to one row per Code"
as "I collapsed your time axis". Metric 7 fails; metric 12 passes narrowly.

`entity_resolutions` is derived from join decisions, not from entities: one
record per `action == "join"`, with `raw_entity = <source filename>` and
`canonical_entity = <first filename>`. There is no entity graph, no alias set,
no ticker resolution, nothing that could tell `Alphabet Inc.` from `Google
LLC`. Metric 8 has nothing to score yet. Conflict detection (metric 9) does not
exist in any form: nothing compares two sources' values for the same cell, so
there is nothing to average wrongly -- the absence is clean, which is the one
piece of good news in this section.

## WHAT IS ALREADY GOOD ENOUGH TO BUILD ON — do not touch these

The SSRF and redirect guards (`_check_url`, `_is_public_address`,
`redirect_guard`), imported by `browser.py` rather than re-implemented.
`robots_check` and the refusal it produces. `Provenance` and its
`licence`/`lastModified`/`knowableAt` honesty, including `_licence_of` reading
only what the response actually said. The `.provenance.json` sidecar.
`_safe_name`, `sniff_suffix`, `artifact_suffix`, `_claim_path`. `download` +
`_unpack` + `_pick_member` + `_trim_preamble` + `verify`. The PDF text-layer
path with its `how`/`confidence`. `open_page`'s HTML-table extraction.
`fetch_api`'s mid-stream ceiling, partial-file unlink, and zero-byte case.
`RenderedPage`'s separation of `gated` from `error` and its `method`/
`escalation` fields. `_refused`'s problem+remediation shape. `dataset_combine`'s
four outcomes and its refusal of a fan-out. `DatasetLineageReport`'s
three-valued checks and its `unsatisfied_features`. The partial report's
declined-versus-unreachable distinction. Every one of these is the product's
character, and all three runs' honesty came from them.

## RANKED, BY WHAT FORGE NEEDS FIRST

    1  dataset_combine cannot key on (entity, period). Forge's own examples are
       panels. Everything downstream is wrong until this is right, and it is
       wrong SILENTLY-ENOUGH that a lineage reader would not catch it.
    2  discover_sources ingests .provenance.json. One line. Until it is fixed
       no measurement of Forge means anything, because the sidecar wins.
    3  fetch_api -> profile_dataset has no _pick_member and no _trim_preamble,
       though both exist. This is the wall run 3 actually hit on real
       government data, and the code to clear it is already written.
    4  Nothing compares url to finalUrl. A query-dropping redirect reads as a
       successful search (classes D and H).
    5  No per-cell provenance slot anywhere, and three different types already
       named Provenance. Decide the one notion before writing the fourth.
    6  L3 cannot be requested and its trigger misses every modern dashboard.
       force_browser exists with no caller.
    7  No catalog API is ever queried, so "look for the dataset before building
       it" rests entirely on the model recalling a URL -- measured 2/2 dead on
       the roadmap's own example request.
    8  run_python is an unrecorded acquisition door with full network.
    9  Every escalation costs two HTTP fetches; no backoff; Retry-After honoured
       only on the Playwright path.
    10 No completeness notion: no pagination cursor, no evidence map, no
       stopping condition other than the step budget.
