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
