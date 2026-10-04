# BUILD_SCOUT_WIRING — the routes that existed and had no caller

Charter SCOUT_WIRING. Agent B, Harness Architect. Start commit `f33c330`.

The spec is `FIELD_SCOUT.md`. Its central result is the reason this ledger is
short on new capability: `browser.py` and `acquire.py` already hold the Playwright
path, the SSRF and redirect guards, `robots_check`, `_pick_member`,
`_trim_preamble`, `_unpack` and the PDF text layer, and classes A, B, C, E, I and
K all PASS. **Nearly every ranked gap is a capability that exists and is not
reached.** So this is wiring, one line of trigger per working engine, and the
discipline is to resist writing a second renderer beside the one that works.

Gate 2 domains, grepped `-riw` four ways (`ledgers/`, `backend/tests/`,
`backend/scripts/`, `backend/app/`), 0 hits each: **SWINGLE**, **BUDDLE**.
(QUERN was checked first and is burned — 2 hits in `ledgers/`, 6 in
`backend/tests/`. GARDEROBE is clean and held in reserve.)

---

## GATE 3 — three questions, predictions committed BEFORE any code

### Q1. Wiring `_unpack` into `fetch_api` — is that the whole of item 3?

**Prediction: no, it clears one wall and exposes the next.** `_unpack` and
`_trim_preamble` are independent recoveries chained only inside `verify()`, and
`fetch_api` deliberately does not verify ("this capability must not be able to
report a figure"). So wiring the unpack alone moves run 3's wall from pandas'
`Multiple files found in ZIP file` to exactly the next error the survey recorded
— `ParserError: Expected 3 fields in line 5, saw 72` — one step further along
and still a dead end. I predict the fix needs **two** landings in two different
places: the unpack at acquisition (where `download` already does it, so
provenance names the data file and not the archive) and the preamble retry at
READ time, in `profile_dataset` and `inspect_rows`, because those are the two
tools the measured run actually reached for. And I predict a synthetic fixture —
a 3-member zip whose data member carries a 4-line banner — reproduces both walls
in sequence on the start commit, which is how I will know the second one is real
and not inferred from the survey's prose.

### Q2. Does a composite join key need more than "try the subsets"?

**Prediction: yes, and the naive version picks a key that is wrong while
joining correctly.** Two real panel files share more than two columns (an entity
name, an entity code and a period), so several 2-subsets are unique on the right
with full overlap. Enumerating subsets and taking the largest, or the first, gets
a correct row count and reports a key with a passenger column in it — and the
key is what the lineage tells the user they were joined on. I predict the
discriminating evidence is already in `_Scored`: take the **smallest** composite
that identifies rows on the right, and require every column in it to actually
reduce duplicates, so a column that tightens nothing is dropped rather than
carried. I predict without that requirement the fix passes a row-count test and
fails a key-identity test, which is why both get written.

### Q3. Is `url != finalUrl` the comparison, or is it too noisy to ship?

**Prediction: too noisy, and the load-bearing comparison is narrower.** A bare
inequality fires on a trailing slash, a case-folded host, a `utm_` strip and
every ordinary canonicalisation, and a warning that fires on all of those is one
a caller learns to ignore — which puts class D back where it started. I predict
the only redirect that makes a failed search read as a successful one is one that
**drops query parameters the request carried**: `catalog.data.gov/dataset?q=...`
→ `catalog.data.gov/` loses the `q` that WAS the question, and the returned page
is full of plausible dataset links. I predict a path-only change must not warn,
and that a mutation test flipping the comparison to bare inequality will light up
on a benign trailing-slash fixture — that is how the narrowness gets defended
rather than asserted.

---

## MEASUREMENTS AND DISPOSITIONS

(appended below as the work lands — nothing above this line is edited after commit)
