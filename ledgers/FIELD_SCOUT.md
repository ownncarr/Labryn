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
