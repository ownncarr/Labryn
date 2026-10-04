# BUILD_CATALOG — asking whether the dataset already exists

Charter CATALOG. Agent B, Harness Architect. Start commit `a3e6fcd`.

The spec is `FIELD_SCOUT.md` item 7, the one item the previous seat
(`BUILD_SCOUT_WIRING.md`) explicitly refused as "a new capability, not a route
with no caller". The measured defect: the roadmap's **mandatory first move** —
ask whether the dataset already exists before crawling — is answered today by
`propose_candidates`, which is pure model recall, and which returned **2 of 2
dead URLs** on the roadmap's own flagship request while returning 2 of 2 live on
a heavily-memorised one. **No catalog API is queried anywhere in the
repository.** `web_search` is OpenAlex, a scholarly index: on both requests it
returned five papers and zero catalog entries.

Gate 2 domains, grepped `-riw` four ways (`ledgers/`, `backend/tests/`,
`backend/scripts/`, `backend/app/`), 0 hits each: **DIBBLE**, **MATTOCK**.
(SCUTCH, SPILE and WITHY were checked first and are all burned — SCUTCH 2+2,
SPILE 1+1, WITHY 8+6+2. KEEVE, SNATH, GAMBREL and PEAVEY are clean and held in
reserve.)

Gate 1 green before the first edit: 68 passed across
`test_no_benchmark_vocabulary_reaches_the_model`,
`test_the_gate_does_not_refuse_its_own_vocabulary`,
`test_vocabularies_are_derived` and `test_prompt_compression`.
`__pycache__` cleared first.

---

## THE TEN REQUESTS, WRITTEN BEFORE ANY REGISTRY WAS PROBED

Recorded here, before a line of code and before I knew which registry answers,
so that the recall number cannot be a number I tuned toward. None of them is
the request the defect was measured on, none names a portal, and they are spread
across continents, disciplines and government levels on purpose.

     1  daily river discharge for gauged catchments in New Zealand
     2  municipal solid waste tonnage by city in Canada
     3  road traffic collision casualties by local authority in Great Britain
     4  global tree cover loss by country and year
     5  hospital bed occupancy rates by region in Australia
     6  annual commercial fish landings by species and port in the United States
     7  monthly rainfall station records for India since 1950
     8  electric vehicle charging station locations in the Netherlands
     9  antimicrobial resistance isolate counts by pathogen in Europe
    10  soil organic carbon measurements with depth for African sites

The survey's two requests — county-level US cancer incidence, and CO2 emissions
per capita by country — are measured too, and reported **separately**, because
they are the ones the fix was designed around and mixing them into the recall
figure would flatter it.

## GATE 3 — three questions, predictions committed BEFORE any code

### Q1. Does a catalog query raise VERIFIED-candidate recall, or only move the failure?

The bar is not "a registry answered". It is `probe()` saying the link is a data
file this harness can read — the same bar a hallucinated URL fails.

**Prediction: it raises recall, and it moves the dominant failure from 404 to
an honest different one.** CKAN's `package_search` returns `resources[]` whose
`url` is frequently a landing page, an ArcGIS service, an HTML viewer or a
`.xlsx`, and `probe` refuses `text/html` outright and `_safe_name` refuses any
suffix outside `ALLOWED_SUFFIXES`. So I predict a large candidate count and a
large refusal count in the same run. Concretely: the model-recall baseline gets
at least one VERIFIED candidate on **2 to 4 of the 10**; with catalogs, **6 or
more of 10**; and the commonest post-fix failure is "the record's resource is a
page, not a file", not a 404. I also predict a non-trivial share of catalog
resource URLs are `http://`, which `_check_url` already refuses — recorded as a
refusal, not worked around.

### Q2. Is one adapter enough, or is each registry its own shape?

**Prediction: one adapter covers CKAN and the portal list is then pure
configuration; the others are not free.** `/api/3/action/package_search` is the
same endpoint and the same JSON on every CKAN portal, so N portals cost one
adapter plus N hostnames — which is configuration, not a special case. Socrata's
discovery API is a different shape AND, I predict, requires the download URL to
be **constructed** from domain + four-by-four id rather than read out of the
response: that would be the one place in this charter where I invent a URL, and
inventing URLs is the defect I am here to remove, so I predict I either read it
from a field the response actually carries or I do not ship Socrata. Zenodo
needs a third adapter. DataCite and Figshare, I predict, return landing pages
with no file link in the search response at all, so each result would cost a
second request — more than a discovery step may spend — and I predict I refuse
both and say so rather than half-building them.

### Q3. Does the catalog's licence ever disagree with the response's, and where must it live?

**Prediction: it disagrees almost always, in one direction, and merging them
would be the quiet defect of this build.** CKAN and Zenodo declare a licence on
the RECORD; the file's own HTTP response typically declares none. So I predict
`Provenance.licence` stays `""` — correctly, that field's contract is "whatever
the response ACTUALLY said, verbatim ... never inferred from the host" — for a
file whose catalog record says CC-BY. Writing the record's string into it would
turn a third party's claim into the publisher's own declaration, which is
exactly `_licence_of`'s stated refusal with one more hop in it. So the catalog's
licence must live on the `Candidate`, attributed to the registry that said it,
and `licenceKnown` on the fetch record must stay false. I predict the test that
proves this matters is a mutation that merges them, and that without that test
nothing in the suite would notice.

---

## MEASUREMENTS AND DISPOSITIONS

(appended below as the work lands — nothing above this line is edited after commit)

Taken 2026-10-05 against start commit `a3e6fcd`, `backend/.venv`,
`openai/gpt-oss-20b` via openrouter. Model liveness proved by a `PONG-<nonce>`
round trip — `describe_active_model()` reported `is_mock: True, reason: "not
yet initialized"` on the same process that then returned `PONG-d2d97ee6`
exactly, so the flag lied in that direction again. `__pycache__` cleared before
every baseline.

Red baseline derived in a detached worktree at `a3e6fcd`. The new file does not
COLLECT there — `A.Catalog` does not exist at module scope — so the red was
attributed by name rather than counted: at the start commit **none** of
`Catalog`, `CATALOGS`, `catalog_candidates`, `_CATALOG_READERS`,
`_CATALOG_DATA_FORMATS`, `_looks_like_data`, `_ckan_records`, `_dcat_records`,
`_zenodo_records`, `_catalog_why`, `CATALOG_BUDGET_SEC`, `CATALOG_ROWS` or
`CATALOG_MAX_CANDIDATES` exists; `Candidate` has no `catalog` field and
`to_dict` has no `catalog` key; and the source of `discover` + `find_all`
contains the word "catalog" zero times. All 24 tests are red there by
construction, none of them vacuously green.

## THE NUMBER — verified-candidate recall, measured in both arms

Two bars, because only one of them is the product's:

    probe   the link resolves and the server says it is a data file
    parse   the bytes were downloaded and `verify` turned them into rows

The ten fresh requests, committed above before any registry was probed:

                              >=1 probe-ok      >=1 PARSED
    model recall (baseline)      0 / 10            0 / 10
    registries                   8 / 10            6 / 10

The baseline produced **27 proposals across the ten requests and every single
one was dead**: 12 "that link is a web page, not a data file", 12 × 404,
3 × 403. That is worse than the survey's 2-of-2 and it is the same failure —
`www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3210016&format=csv`,
`canada.ca/content/dam/ccc/municipal-solid-waste-generation-by-municipality.csv`
— plausible paths on the right publishers that do not exist.

The two requests the fix was designed around, reported separately as promised:

                              >=1 probe-ok      >=1 PARSED
    model recall                 1 / 2             1 / 2
    registries                   2 / 2             2 / 2

The model arm reproduced the survey exactly: the CO2 request found OWID's real
CSV (26,509 × 4) and the county-level cancer request found nothing. So the
baseline is not a bad day — it is the measured shape, twice, three weeks apart.

**THE HONEST CAVEAT, AND IT IS THE BIGGEST THING IN THIS LEDGER.** "Verified"
here means what it meant in the survey: a real, readable data file at a real
address. It does **not** mean the dataset that was asked for, and on my own
reading only **1 or 2 of the 6** parsed hits are. A request for Australian
hospital bed occupancy parsed a London deaths-by-age CSV; a request for Dutch
EV charging points parsed a Montreal one; the Canadian municipal solid waste
request parsed an actual Canadian municipal-solid-waste diversion file, which
is right. The registries are KEYWORD CATALOGS being handed a research
sentence, and they return the best of whatever matched. So what changed is not
"Labrynn finds the right dataset": it is that **the discovery step no longer
comes back empty-handed, and everything it comes back with can be checked**.
Relevance is measured by nothing, which is stated below as a refusal rather
than papered over.

## WHAT A READER CAN NOW SEE ABOUT WHY A DATASET WAS CHOSEN

Before: a URL, a title, and a sentence the model wrote about a link that was
usually a 404. Nothing said where the suggestion came from, because there was
nowhere for it to come from.

Now, per candidate, `Candidate.catalog` carries `registry`, `recordId`,
`recordUrl`, `rank`, `of`, `licence`, `licenceKnown` and `format` — and
`Candidate.why`, which `ChatPanel`'s source offer **already renders per row**,
reads as a sentence: *"open.canada.ca's dataset search returned this record,
ranked 1 of 4; the record declares Open Government Licence - Canada."* No
frontend change was needed for that line to reach a screen, which is why it is
a sentence and not only a dict.

`of` is in there for a measured reason: `rank 1 of 1` and `rank 1 of 40` are
not the same claim, and a rank without its pool is a number that reads as
authority.

Measured across the ten requests: 46 catalog candidates offered, **34 carrying
a licence the record declared** and 12 carrying none — and the 12 read as "the
record declares no licence, so the terms are unknown", never as permission.

## GATE 3, ANSWERED

### Q1 — HELD, and the direction of the miss was right

Predicted 2-4 of 10 for the baseline and 6+ of 10 with catalogs. Measured
**0 of 10** and **8 of 10**: the direction and the magnitude held and the
baseline was worse than predicted. The predicted failure shift held too — the
dominant post-fix outcome is not a 404 but *"N record(s) matched and none of
them names a file this harness can read"*, which is a different and honest
sentence. The predicted `http://` refusals appeared in the measured form
`Refused '/data/dataset/...'`: CKAN resources carrying path-only URLs, refused
by `_check_url` with the hop named, 4 of 46.

### Q2 — HELD, including the part that stopped a build

One CKAN adapter does serve every CKAN portal and the portal list is pure
configuration, as predicted. The prediction about Socrata is the one that
earned its keep: its reply carries **no download URL**, only a domain and a
four-by-four id, so shipping it meant CONSTRUCTING `https://{domain}/api/views/
{id}/rows.csv?accessType=DOWNLOAD` — which is the exact template the survey's
hallucination was built from. I measured it rather than argue it: 12 of 12
constructed URLs probed OK. And then **refused it anyway**, on a different
measurement, recorded below.

Zenodo needed its third adapter and never got asked. DataCite and Figshare
returned landing pages with no file link, as predicted, and were refused.

### Q3 — HELD

CKAN and DCAT both declare a licence on the record; the files themselves
declare none. Measured: open.canada.ca returns "Open Government Licence -
Canada" for files whose own responses say nothing, and data.gov.uk returns
`license_title: null` routinely. The two are kept apart —
`Candidate.catalog["licence"]` for the record's claim, `Provenance.licence` for
what the response said, `licenceKnown: false` on the latter — and
`test_the_records_licence_is_never_written_into_the_fetch_record` is the
mutation that proves the merge would otherwise go unnoticed. The `str(None)`
trap is tested too: a licence rendered as the word "None" is a licence called
None.

## THE REGISTRIES, AND WHAT EACH ONE ACTUALLY DID

Every one probed live before it was written into `CATALOGS`, and the entry in
the file carries the measurement rather than a shrug.

    data.gov         SHIPPED. Its CKAN API IS GONE: /api/3/action/package_search
                     answers 404 with a FastAPI-shaped {"detail":{},"message":
                     "Not Found"}. The live API is a DCAT /search documented in
                     its own openapi.json. A CKAN-only build would have silently
                     lost the largest portal there is. Contributed 0 candidates
                     on the ten (see the conjunctive-search finding below) and a
                     real EPA .csv on the cancer request.
    data.gov.uk      SHIPPED. 14 candidates offered, 13 probe-ok, 4 of the 6
                     parses.
    open.canada.ca   SHIPPED. 32 offered, 28 probe-ok, 2 of the 6 parses.
                     Declares a licence on nearly every record, and a 20-second
                     crawl-delay, which is why one request is the whole budget.
    data.gov.au      LISTED, NEVER ASKED. Its robots.txt disallows that path.
                     Australia therefore has no coverage, and the gap has a
                     reason rather than an oversight.
    zenodo.org       LISTED, NEVER ASKED. robots.txt: "Disallow: /api", with
                     "Allow: /api/records/*/files" -- which is not a search
                     path. Its reader is written and its row is real, so the
                     refusal is the ROBOTS CHECK declining a request this code
                     was ready to make. If Zenodo opens that path it works with
                     no edit.

## REFUSED, WITH THE MEASUREMENT

* **Socrata.** The one refusal worth reading. Its discovery API answers EVERY
  query with something: on `xqzjvbl nonsense token hospital bed occupancy` — a
  string containing an impossible token — it returned 3 datasets while
  data.gov, data.gov.uk and open.canada.ca all returned **0**. It matches the
  words it liked. Its constructed CSV export probed OK 12 times out of 12, so
  adding it would have taken this build's headline from 8 of 10 to **10 of
  10** while offering Edmonton weather and MTA subway orders for a request
  about Indian rainfall. **A registry that cannot say "no record matches"
  cannot raise recall, only the number.** The ability to answer zero is the
  property that makes a registry's answer informative, and it is now the
  admission test — stated in the file so the next person does not add Socrata
  for the metric.
* **data.europa.eu.** Its CKAN proxy honours the query (nonsense gives
  count=0) and returns `resources[].url = null` for every resource, so one
  request can never yield a file link. Its native search returns
  `distributions[].access_url` LISTS pointing at WMS services and directory
  indexes, with multilingual title objects and `license: null`. A third adapter
  for links that are services.
* **DataCite and Figshare.** Both answer; both return landing pages with no
  file link in the search reply, so each result costs a second request — more
  than one discovery step may spend. Figshare also ignored the query:
  `search_for=river+discharge` returned a grant tracker and a paper on coal
  blending, newest first.
* **A query rewrite, of any kind.** This is the measured one to read.
  data.gov's `/search` is CONJUNCTIVE: `q=tree cover loss` returns 3 records
  and `q=global tree cover loss by country and year` returns **0**. Short
  queries work on every registry; research sentences do not. The obvious lever
  is to send fewer words, so I measured the only subject-blind version of it —
  dropping English function words — across all ten requests: data.gov went
  **0 to 0 on all ten**, and data.gov.uk moved on three (0 to 3, 1 to 2,
  2 to 3). It buys almost nothing and it is a rewrite. **A rewrite that worked
  would be one I tuned against these ten requests, which is the thing the
  brief forbids.** The honest framing is that the QUERY is composed one layer
  up, by the caller, and "ask a keyword catalog in keywords" belongs to whoever
  owns that composition — named below as a handoff with the evidence attached.
* **A relevance filter.** The roadmap assigns relevance to the model
  ("whether evidence is relevant" is one of the four things the LLM decides),
  nothing is downloaded without approval, and every row now says which registry
  ranked it where, out of how many, under what licence. A word-overlap floor
  would silently drop synonym matches, which is the failure mode of every cheap
  relevance heuristic. Not built. The gap is stated in the caveat above rather
  than hidden behind a filter that looks like an answer.
* **An env var for the registry list.** A second configuration channel nobody
  asked for. The constant IS the configuration, and adding a portal is adding
  a row.
* **A fourth `Provenance`.** `Candidate.catalog` is a plain dict on an existing
  dataclass. The notion is "who said this dataset exists", recorded before
  anything was fetched; it is not the fetch record, not the consent stamp and
  not the grounding tier, and it does not borrow the name.
* **Touching `_fetch_bytes`, `probe`, `_check_url`, `_licence_of`,
  `robots_check` or the SSRF and redirect guards.** `_fetch_bytes` has no
  timeout parameter and a shorter one would have bounded the phase better; it
  lives in the reading half, which is not this charter's, so the phase got its
  own budget instead and stops rather than reaching into another seat's
  function.
* **L4, per-cell provenance, `run_python` as an acquisition door, and the
  completeness notion.** Still not this charter's, and nothing here is stubbed
  toward them.

## WHAT IS REACHABLE, STATED PLAINLY

`catalog_candidates` is wired into **both** candidate lists that exist:
`find_all` (limit 4, because it DOWNLOADS every attempt) and `discover`
(limit 12, because it probes). `find_all` is the live path —
`DatasetSynthesisEngine.synthesize_dataset` calls it, behind
`POST /datasets/synthesize`.

`discover` **has no caller anywhere in `backend/app`**, which I found while
wiring it. It is the better surface — it probes rather than downloads, and it
is the one that renders declining registries as rows a user can see — and it is
reached by nothing. That is a route with no caller, one layer above the ones
the last seat fixed, and it is a handoff below rather than a fix here, because
the callers would be `capabilities.py` and `agent_loop.py`.

**The model still cannot ask whether a dataset exists.** There is no discovery
capability in the registry — the model's only doors are `fetch_api`,
`fetch_source`, `open_page`, `read_page`, `web_search`, `profile_dataset` and
`inspect_rows`, every one of which needs a URL it already has. So the roadmap's
*mandatory first move* is now built, measured, and **unreachable from a model
turn**. The patch is below.

## THE PROMPT BUDGET: ZERO, MEASURED

No `ACTION_SCHEMA` property, no capability, no description, no prompt text.
`preamble_tokens(alpha_reachable)` is **9,254 at `a3e6fcd` and 9,254 here** —
measured in a detached worktree at the start commit, not asserted.

Two things found while measuring it, both worth carrying forward:

* The brief's figure is confirmed from the other side. `a3e6fcd` added ONE
  `ACTION_SCHEMA` property (`render`) and the preamble went 9,244 to 9,254:
  **+10 tokens**, exactly as the brief measured, and nowhere near +644.
* `test_two_producers_one_sentence::test_the_preamble_is_unchanged_at_the_alpha_ceiling`
  still asserts 9,244 and therefore **fails at `a3e6fcd` before this charter
  touched anything** — verified by running it in a worktree at that commit. It
  belongs to whoever shipped `render`; the headroom is now 26 tokens, not 36.
  `test_prompt_compression` is green.

## PATCHES FOR SEATS THAT OWN THE FILE

### A. The model cannot ask. Three edits, and the cost is MEASURED

The engine is built, wired into both candidate lists and tested. The last inch
is a door the model can open, and it is `capabilities.py` + `agent_loop.py`.

**The cost, measured on this machine rather than quoted:** `query` is ALREADY
a property of `ACTION_SCHEMA` (`web_search` uses it), so this needs **no new
property**. Adding `find_dataset` to the tool enum moved
`preamble_tokens` 11,336 → 11,375 over the full tool set: **+39 tokens**, paid
on every call. The catalogue line below is **+69** by `estimate_tokens`, paid
on the turns the tool is offered. So **+39 always, ~+108 when offered** — not
+644, and not +10 either, because the seat before me was adding a property and
this adds a branch.

`capabilities.py`, beside `_web_search`:

    def _find_dataset(query: str) -> dict[str, Any]:
        """Ask the public dataset registries whether this dataset exists.

        Returns {ok, query, note, candidates, registriesSilent}. NOTHING IS
        FETCHED and nothing is verified: each candidate is a record a registry
        listed, carrying the registry that listed it, its rank, and the licence
        the RECORD declared — which is not the file's own licence and is
        labelled so. `registriesSilent` is one sentence per registry that
        contributed nothing, including the ones that declined by robots.txt,
        because "no registry had this" and "three were not asked" are different
        facts.
        """
        from app.engines import acquire

        found, notes = acquire.catalog_candidates(query)
        return {
            "ok": True, "query": query, "note": acquire.CATALOG_NOTE,
            "candidates": [c.to_dict() for c in found],
            "registriesSilent": notes,
        }

(`CATALOG_NOTE` does not exist yet — the honest sibling of `SNIPPET_NOTE`,
saying these are catalog records and not findings. Whoever lands this should
add it in `acquire.py` and I will take the patch.)

`ACTION_SCHEMA["properties"]["tool"]["enum"]`: add `"find_dataset"`.
No new property: it takes `query`, which is already declared.

And the catalogue line:

    "  find_dataset(query)          — ASK WHETHER IT ALREADY EXISTS, BEFORE YOU GUESS A "
    "URL. It searches public dataset registries and hands back records with the registry, "
    "its rank and the licence the record declares. Ask in A FEW KEYWORDS, not a sentence: "
    "these are keyword catalogs",

**The keyword sentence is load-bearing and it is measured, not style.**
data.gov returns 3 records for `tree cover loss` and **0** for
`global tree cover loss by country and year`. Every registry here is
conjunctive. Telling the model to ask in keywords is the whole of the query
fix, done in the one place it can be done without a rewrite — the caller
deciding what to ask.

### B. `discover` is a route with no caller

`acquire.discover` is referenced from no file in `backend/app`. It is the
surface that probes instead of downloading and the only one that shows a
declining registry as a row. Whoever lands patch A should call `discover`
rather than `catalog_candidates` directly if a shortlist is wanted, and
whoever does not should consider deleting it, because an unreached function
that three charters have now improved is a cost with no return.

### C. The frontend renders one licence and now there are two

`ChatPanel.tsx`'s `SourceOffer` renders `c.provenance.licence || 'licence not
stated'`. The record's licence now arrives on `c.catalog.licence` and reaches
the screen only inside `c.why`'s sentence. The honest render is both, each
attributed — "licence not stated by the publisher · data.gov.uk's record says
UK Open Government Licence (OGL)" — and the `meta` line is where it goes. Not
mine; `frontend/**` is another seat's.

## WHAT I WOULD MEASURE NEXT

Not whether the registries answer — that is settled at 8 of 10. **Whether a
model holding `find_dataset` asks it first, and in keywords.** The failure to
watch for is the one this charter could not test: a model that calls
`find_dataset` with the user's whole sentence gets zero records from every
conjunctive registry and concludes the dataset does not exist, which is a
worse answer than the 404s it replaces, because a 404 is visibly wrong and an
empty catalog reads as a fact about the world. The note already says "That is
an answer about this registry, not about the world" for exactly this reason,
and whether the model reads it is a field measurement, not a test.

Second: relevance. Of the 6 parsed hits on the ten requests, 1 or 2 are the
dataset asked for. The number to move is that one, and moving it is a
judgement the roadmap assigns to the model — so the measurement is whether a
model shown `registry · rank 1 of 4 · licence` rejects a Montreal file for a
Dutch question. Nothing in this charter makes it do so.

## FINAL VERIFICATION, with every non-green test attributed

    tests/test_the_registries_are_asked_first.py   24 passed
                                                   0 collectable at a3e6fcd
    gate 1 (3 vocabulary files) + prompt compression   68 passed
    the charter's own modules (7 files)            168 passed
    the 69-file blast radius                       1,713 passed, 16 failed

The blast radius was taken by grep rather than by test name: EVERY test file
mentioning `acquire`, `Candidate`, `find_all` or `propose_candidates` — 69
files, 15 minutes. A keyword selection on test names would have measured what
it happened to match.

**All 16 failures were run again in a detached worktree at `a3e6fcd` and fail
IDENTICALLY there — 16 failed, 39 passed, same names.** None is this
charter's. Eleven of them are one fact: the `render` property shipped in
`a3e6fcd` moved the alpha preamble 9,244 → 9,254 and eleven tests assert the
old number, several of them named "costs no preamble" / "spends no tokens"
from earlier rounds that genuinely cost nothing. The remaining five —
`test_provenance_survives_the_process` (2), `test_agent_loop_wiring` (2) and
`test_a_switched_model_continues_from_state_not_a_transcript` (5, of which two
share the preamble cause) — are other seats' in-flight work in this shared
checkout; the first two were already attributed the same way in
`BUILD_SCOUT_WIRING.md`.

A red that eleven files assert in eleven different sentences is worth one note
to whoever owns `agent_loop.py`: the alpha preamble is **9,254**, the headroom
is **26 tokens**, and eleven tests say 9,244. That is one number to move in
eleven places, and `test_prompt_compression.py:190`'s own comment warns about
exactly this — a constant copied as a literal into tests that no reader of the
constant would look at.

## ONE THING CLOSED AFTER THE FIRST COMMIT

The records-to-candidates conversion sat OUTSIDE the try that promises "never
an exception". The readers all use `.get()`, so a registry schema change yields
empty records rather than malformed ones and the live path was never at risk —
but a reader that returned a record missing a key it promised would have raised
out of `catalog_candidates` and cost the whole run, which is the one failure
this phase exists not to have. It is built inside the guard now, and the pair
of tests is the pair that matters: a reader that breaks its promise costs one
registry and names `KeyError`, and every shipped reader keeps the promise on
four replies it has never seen — which is what a schema change looks like from
in here, present keys with absent contents.

    tests/test_the_registries_are_asked_first.py   26 passed
    charter modules + gate 1 re-run               227 passed
