# Labrynn flagship demo — semiconductor research system

**Feasibility study with evidence.** Every source claim below was tested by an actual HTTP
request using Labrynn's own headers (`User-Agent: Labrynn/0.1`), and every statistic was
computed end to end on the data that came back. Probe scripts, raw responses and the
proof-of-concept live beside this file.

- `probe_sources.py`, `probe2.py`, `probe3.py`, `probe4.py` → `probe*_results.json`
- `poc.py` → `poc_output.txt`
- `data/` — the fetched samples

**Verdict: buildable.** Four of the five input families the vision names are available free,
keyless, and on a licence a commercial product can stand on. One — sentiment — is *not*
obtainable in the form the vision imagines, and the honest substitute is weaker and more
interesting. The demo's spine has been run: real numbers are in §5.

---

## 1. The data — what actually works

Tested 2026-09-10. "acquire" = would `acquire.fetch_source()` accept the response today,
judged against the real constants in `backend/app/engines/acquire.py`
(`ALLOWED_SUFFIXES`, `REJECT_CONTENT_TYPES`, `_TYPE_SUFFIX`).

### 1.1 Works, keyless, licence-clean — build on these

| Input | URL | Format | Cadence | History | Licence | acquire |
|---|---|---|---|---|---|---|
| Semi industrial production | `fred.stlouisfed.org/graph/fredgraph.csv?id=IPG3344S` | CSV | monthly | 1972-01 → | US federal, public domain | ✅ path suffix |
| Semi capacity utilisation | `…?id=CAPUTLG3344S` | CSV | monthly | 1972-01 → | public domain | ✅ |
| Semi PPI (pricing power) | `…?id=PCU334413334413` | CSV | monthly | 1967-01 → | public domain | ✅ |
| Computer/electronics new orders | `…?id=A34SNO` | CSV | monthly | 1992-02 → | public domain (Census M3) | ✅ |
| Computer/electronics inventories | `…?id=A31STI` | CSV | monthly | 1992-01 → | public domain | ✅ |
| Korea exports (Asia demand proxy) | `…?id=XTEXVA01KRM667S` | CSV | monthly | 1957-01 → | OECD MEI via FRED | ✅ |
| Copper price | `…?id=PCOPPUSDM` | CSV | monthly | 1992-01 → | IMF via FRED | ✅ |
| **PPI silicon** | `…?id=WPU06140341` | CSV | monthly | 1973-12 → | public domain (BLS) | ✅ |
| PPI industrial electric power | `…?id=WPU0543` | CSV | monthly | 1958-01 → | public domain | ✅ |
| Retail electricity price | `…?id=APU000072610` | CSV | monthly | 1978-11 → | public domain | ✅ |
| Rates / macro | `…?id=DGS10, DGS2, FEDFUNDS, CPIAUCSL, NFCI, VIXCLS, DTWEXBGS, GDPC1` | CSV | daily–quarterly | 1947 → | public domain | ✅ |
| **Vintage macro (point-in-time)** | `alfred.stlouisfed.org/graph/alfredgraph.csv?id=X&vintage_date=YYYY-MM-DD` | CSV | per vintage | 1990s → | public domain | ✅ |
| **Hyperscaler capex** | `data.sec.gov/api/xbrl/companyconcept/CIK{cik}/us-gaap/{concept}.json` | JSON | quarterly | 2008 → | US public domain | ✅ content-type |
| SEC company facts / frames | `data.sec.gov/api/xbrl/{companyfacts,frames}/…` | JSON | quarterly | 2008 → | public domain | ✅ |
| **SEC full-text search** | `efts.sec.gov/LATEST/search-index?q=…` | JSON | on filing | 2001 → | public domain | ✅ |
| Attention proxy | `wikimedia.org/api/rest_v1/metrics/pageviews/per-article/…` | JSON | daily | 2015-07 → | **CC0** | ✅ |
| Tech-forum discussion | `hn.algolia.com/api/v1/search_by_date?…` | JSON | live | 2007 → | HN content, no explicit commercial grant | ✅ |
| World Bank indicators | `api.worldbank.org/v2/en/indicator/{id}?downloadformat=csv` | ZIP | annual | 1960 → | CC-BY 4.0 | ✅ (`.zip` allowed) |

FRED's graph-CSV route needs **no API key**, returns `application/csv`, and served every
series above on the first attempt. This is the single most load-bearing finding in the study.

### 1.2 Works, but with a caveat you must state out loud

| Source | Caveat — measured |
|---|---|
| `FRED SP500` | Returns only **2016-09-09 →** . Exactly 10 years. S&P's licence, showing through FRED. Any S&P-derived series is a 10-year window, not a history. |
| `FRED NASDAQ100 / NASDAQCOM` | Full history (1986 / 1971). But these are **Nasdaq OMX copyrighted** inside FRED. Fine to *compute* on; **do not redistribute the series** through the signal API. |
| `OECD SDMX` | 200 OK, real CSV, but content-type is `application/vnd.sdmx.data+csv; version=2` → **`acquire.fetch_source` REJECTS it** ("that link doesn't say what kind of file it is"). One line in `_TYPE_SUFFIX` fixes it. |
| `BLS API v1` | Keyless and works — but returns **33 months only** (measured: 2024-01 → 2026-07). More history needs a free v2 key. |
| `GDELT DOC 2.0` | Real, free, 15-minute cadence. But: hard rate limit **"one request every 5 seconds"** (measured 429), and `api.gdeltproject.org` gave **intermittent TLS handshake timeouts** across three separate probe rounds. Usable with a cache; **never live on stage**. |
| `ALFRED graph CSV` | **Works for some series and not others, and the ones it fails on are the demo's primary series.** GDPC1 vintages: fetched first try, twice. `IPG3344S`, `CAPUTLG3344S`, `A34SNO` with `&vintage_date=`: **31 attempts across three independent background rounds, zero successes** (`ReadTimeout` / `RemoteProtocolError`), at 60s, 120s and 180s read timeouts, and with the query narrowed by `&cosd=2015-01-01`. The same series without `vintage_date` returns 200 in under a second. This is not host flakiness — it is `vintage_date` failing on these series. See §2. |
| `SEC data.sec.gov` | Accepted `Labrynn/0.1` with no 403. But SEC's published access policy asks for a User-Agent carrying a contact address. **Working today ≠ in policy.** Change the UA before this is a product. |

### 1.3 Needs a free API key (instant, no payment)

| Source | Evidence |
|---|---|
| US Census (M3, international trade by HS code) | Every query returned an HTML page titled **"Missing Key"**. Semiconductor exports by HS 8542 are behind this. |
| EIA v2 (electricity by sector) | `{"error":{"code":"API_KEY_MISSING"}}` |
| BLS v2 (full PPI history) | v1 keyless caps at 3 years |
| Alpha Vantage (equity prices) | `demo` key works for IBM only; free key = 25 requests/day |

### 1.4 Does NOT work — do not build on these

| Source | What actually happened |
|---|---|
| **Stooq** (the standard free price CSV) | Returns **796 bytes of `text/html`** with `noindex,nofollow` for *every* symbol, under Labrynn's UA **and** a full browser UA. Its `robots.txt` allows **Bingbot and Googlebot only**. Blocked technically and by robots. |
| **Yahoo Finance chart API** | Technically perfect — SOXX, SMH, ^SOX, SPY, XLK all returned 10 years of JSON with Labrynn's own UA. But `query1.finance.yahoo.com/robots.txt` is exactly `User-agent: *` / `Disallow: /`. **A research engine that claims to respect robots cannot use this.** Its working-ness is a trap, not an option. |
| MarketWatch download | 401 + Datadome captcha redirect |
| Reddit / Pushshift | `403 {"detail":"Not authenticated"}` |
| NewsAPI | 401; free tier is development-only, non-commercial |
| AAII sentiment survey | 403 bot wall |
| LME (metals) | 403 Cloudflare interstitial |
| Google Trends | 400; unofficial endpoint, ToS-hostile |
| SIA monthly billings (WSTS) | No machine-readable series exists. Press releases only. The industry's own headline demand number is **not free** — WSTS subscription. |

### 1.5 The one honest "not obtainable"

**Sentiment, as the vision imagines it, is not available for free on terms a company can
build on.** Licensed news text (Refinitiv, RavenPack, Bloomberg), earnings-call transcripts,
and social firehoses are all paid. Reddit is closed. Twitter/X is paid. NewsAPI's free tier
forbids commercial use.

What *is* free and clean:

1. **Wikipedia pageviews (CC0)** — an *attention* proxy, not a *tone* proxy. Daily, from 2015.
2. **SEC EDGAR full-text search** — count and language of filings mentioning a phrase.
   Corporate-disclosure sentiment. Public domain. Genuinely differentiated.
3. **GDELT tone** — a real tone series, free, but rate-limited and unreliable, and the
   commercial licence position on derived signals is grey.
4. **Hacker News via Algolia** — real technologist discussion, free, no key.

**Say this on stage:** *"Retail and news sentiment is a licensed product. We do not have it
and we are not going to pretend we do. What we have instead is public attention and what
companies themselves said in filings — and, as it turns out, that is enough to answer the
question, because the answer is negative."*

That reframing is the strongest move available, and §4/§6 build on it.

---

## 2. Point-in-time correctness

### What is genuinely point-in-time

**SEC XBRL is the best point-in-time source in this whole study**, and it is free. Every fact
carries a `filed` date — the day it became public. Measured across MSFT/GOOGL/AMZN/META,
2008→2026, 251 quarterly observations:

```
publication lag (quarter end -> filed):  median 29 days, p90 36 days
2026Q2 aggregate capex $165.1bn -> knowable 2026-07-31 (31 days after quarter end)
```

**And capex is essentially never restated.** The A/B in §5 found the restated figure differs
from the first print in **0 of 42 quarters**. So for capex, the leakage risk is *entirely*
timing, not revision. That is a clean, teachable distinction.

**ALFRED gives true vintages for FRED series** — `?id=X&vintage_date=YYYY-MM-DD` returns the
series *as it stood* on that date. Proven: GDPC1 as of 2023-01-27 vs 2024-06-27.

⚠️ **But not for the series this demo runs on.** `vintage_date` on `IPG3344S`,
`CAPUTLG3344S` and `A34SNO` failed on **all 31 attempts across three independent rounds** — every retry, every timeout
setting, with and without a narrowed date window. The same series without `vintage_date`
returns in under a second. So the graph-CSV route delivers point-in-time macro and **not**
point-in-time semiconductor output.

This is a real hole in the demo, and it must not be papered over: **the primary target series
has no working free vintage source via this route.** Two honest options, in order:

1. **FRED/ALFRED REST API with a free key** — `api.stlouisfed.org/fred/series/observations
   ?series_id=IPG3344S&realtime_start=…&realtime_end=…`. A different endpoint from the one
   that fails, and the documented way to do this. **Untested here — it needs a key I do not
   have.** Test it before promising point-in-time on this series.
2. **If that also fails:** state plainly that the semiconductor target is revised and that the
   backtest is therefore optimistic by an unknown amount, and quote the one revision figure
   that *is* measured (GDPC1 growth: mean 0.11 pp, sign flip in 1 of 32 quarters) as an
   order-of-magnitude indication rather than as this series' number.

Option 2 is still a defensible demo — "here is a limitation I can size but not eliminate" is
in character. Presenting the backtest as point-in-time clean without checking option 1 is not.

### Where it breaks

- Macro **is** revised, and the level revision can be misleading. GDPC1 across those two
  vintages: mean absolute **level** revision 8.70% — but that is mostly a base-year rebasing.
  The revision that actually breaks a model is to the **growth rate**: mean 0.11 pp, max
  0.59 pp, and the *sign of the quarterly move flipped in 1 of 32 quarters*. Report the
  growth revision, not the level revision, or you will overstate your own point.
- **ALFRED is unreliable to fetch.** Vintages must be harvested on a schedule and cached.
- **Wikipedia pageviews, GDELT, Stooq-class price data have no vintage concept at all.**
  For pageviews this is fine (they are not revised). For anything survey- or estimate-based
  it is a real limitation and must be stated.
- **`acquire.Provenance` has no field for this.** It records `url, fetchedAt, sizeBytes,
  sha256, contentType, licence`. There is nowhere to record *when a value became knowable*
  as distinct from when Labrynn downloaded it. **This is the single most important missing
  field in the codebase for this demo.** Everything in §3 that says "point-in-time" depends
  on adding `asOfDate` / `knowableFrom` to that dataclass.

---

## 3. The demo as a composed system

Capabilities Labrynn has today, from `agent_loop.py`'s tool list: `list_files`, `read_file`,
`write_file`, `edit_file`, `run_python` (sandboxed, **has network**), `profile_dataset`,
`rank_signals`, `record_hypothesis`, `test_hypothesis` (with `controls` and `stratify_by`),
`fetch_source`, `open_page`, `read_document`, `screen_leakage`, `transform_data`,
`train_model` (**already selects `TimeSeriesSplit` when a datetime column is ≥95%
non-decreasing** — verified in `model_engine.py:291`), `finish`, plus
`save_state`/`load_state` inside the sandbox.

🔴 = capability does not exist today.

### Pipeline A — Macro & rates (standing, daily)
- **In:** FRED `DGS10, DGS2, FEDFUNDS, CPIAUCSL, NFCI, VIXCLS, DTWEXBGS`
- **Steps:** `fetch_source` per series → `transform_data` (resample MS/QS, join) →
  `profile_dataset` → 🔴 incremental append + dedupe (today every run re-downloads the
  full history) → 🔴 schedule
- **Emits:** `macro-conditions` panel + `financial-conditions` signal

### Pipeline B — Semiconductor fundamentals (standing, monthly)
- **In:** `IPG3344S, CAPUTLG3344S, PCU334413334413, A34SNO, A31STI, XTEXVA01KRM667S`
- **Steps:** `fetch_source` ×6 → `transform_data` (resample, YoY) → `profile_dataset`
  → 🔴 ALFRED vintage harvest so each month carries its as-of value
- **Emits:** `semiconductor-output` signal (value, direction, confidence, freshness)

### Pipeline C — Input prices (standing, monthly)
- **In:** `PCOPPUSDM` (copper), `WPU06140341` (silicon PPI), `WPU0543` + `APU000072610` (power)
- **Steps:** identical shape to B
- **Emits:** `semiconductor-input-cost` signal

### Pipeline D — AI capex, point-in-time (standing, quarterly + on-filing)
- **In:** SEC XBRL `companyconcept` for MSFT/GOOGL/AMZN/META × two `us-gaap` concepts
- **Steps:** 🔴 **parameterised multi-call ingestion** (8 URLs, rate-limited, with a concept
  fallback list) → 🔴 **de-cumulation** of fiscal-YTD facts → 🔴 first-print selection by
  `filed` → `transform_data` → 🔴 as-of alignment
- **Emits:** `ai-infrastructure-capex` signal, each quarter stamped with its knowable-from date
- **Note:** `fetch_source` takes exactly one URL and no loop. `run_python` *can* do the loop
  (the sandbox has network) — but a file a script writes carries **no `Provenance` and no
  citation**, so the resulting dataset is un-citable. That gap is architectural, not cosmetic.

### Pipeline E — Attention & disclosure language (standing, daily/weekly)
- **In:** Wikimedia pageviews (Nvidia, TSMC, Artificial_intelligence, Data_center);
  SEC full-text search counts for "AI infrastructure", "capacity constrained", "AI capex";
  optionally GDELT tone (cached, 5s-spaced)
- **Steps:** 🔴 rate-limited paging with backoff → `transform_data` (weekly log-diff) →
  🔴 reconcile disagreeing sources and *record that they disagreed*
- **Emits:** `semiconductor-attention` signal

### Dependency analysis
- **In:** B, C, D, E + A
- **Steps:** `transform_data` join → `screen_leakage` → `rank_signals` →
  🔴 **lead-lag / temporal-precedence testing** → 🔴 **HAC standard errors and effective
  sample size** → 🔴 stationarity diagnostics
- 🔴 confirmed: `requirements.txt` has pandas, numpy, scikit-learn, scipy — **no
  statsmodels**. `test_hypothesis` is cross-sectional: `controls` gives an adjusted OLS or
  logistic coefficient, `stratify_by` gives Simpson's-paradox detection. Neither is a
  lead-lag test. The PoC had to implement Newey-West by hand.

### Competing hypotheses → experiments → signal
- `record_hypothesis` with `falsifiers` as machine-checkable `{statistic, comparator,
  threshold}` triples **already exists and is exactly right for this.** Four hypotheses,
  pre-registered, each with its falsifier. This is the strongest existing fit to the vision.
- `train_model` gives cross-validated tournament vs a dummy baseline with `TimeSeriesSplit`.
  🔴 What is missing is *walk-forward with an expanding window against named baselines*
  (persistence, constant, previous model version) and a Diebold-Mariano-style comparison.
- 🔴 Signal store, signal API, lineage, invalidation, drift detection, program memory,
  experiment comparison — all ten items in VISION §"What this implies that does not exist
  yet" are confirmed absent, plus two more found here (`Provenance.asOfDate`; provenance for
  script-assembled datasets).

### Acquisition-path gaps worth one line of code each
- `_TYPE_SUFFIX` has no entry for `application/vnd.sdmx.data+csv` (OECD) or
  `application/x-download` (Alpha Vantage) → both rejected.
- `ALLOWED_SUFFIXES` has no `.xlsx`/`.xls`/`.txt`/`.xml`. `read_document` *can* read XLSX —
  but only for a file **already in the workspace**, and there is no capability that puts a
  non-allowlisted file there. Most BLS and Census bulk exports are therefore unreachable.

---

## 4. The four rival hypotheses

Target throughout: **semiconductor industrial production YoY** (`IPG3344S`) — a real-economy
quantity, not a price. This is deliberate: it keeps H1–H3 entirely on public-domain data and
away from the equity-licence problem, and it keeps the positioning off "predicts stock prices".

### H1 — AI capex drives semiconductor demand
- **Test:** lead-lag cross-correlation of point-in-time hyperscaler capex YoY against semi IP
  YoY across leads −4…+4 quarters, with effective-sample-size-corrected p-values; then HAC OLS.
- **Discriminates by:** *temporal precedence*. If capex drives demand, the correlation must
  peak at a **positive** lead (capex first). A peak at 0 or negative means capex is coincident
  or lagging, and H1 in its useful form is dead.
- **Falsifier:** `argmax|r| <= 0` OR `p_eff >= 0.05` at every positive lead.
- **Vocabulary:** "capex is associated with, and slightly *lags*, semiconductor output" —
  never "drives".

### H2 — It is really expected earnings
- **Test:** the same lead-lag on semiconductor PPI YoY (realised pricing power) and on
  NASDAQ100 YoY (a forward-looking expectations proxy); then a joint HAC regression of semi
  IP on capex + PPI, and on capex + expectations.
- **Discriminates by:** *which survives the other*. If an expectations proxy leads and capex
  does not, H2 beats H1. If capex's coefficient collapses when expectations enter, H2 wins.
- **Falsifier:** capex coefficient retains sign, magnitude within 30%, and `p < 0.05` after
  the expectations proxy is added.

### H3 — Input prices are an indirect supply signal
- **Test:** lead-lag on copper YoY, PPI silicon YoY, PPI electric power YoY.
- **Discriminates by:** *sign and lead*. A supply-constraint story predicts input prices
  **lead** output with a **negative** sign (cost up → output down). A demand story predicts
  input prices **lag** output with a positive sign (output up → inputs bid up). The two are
  distinguishable, which is exactly the point.
- **Falsifier:** best lead ≤ 0, or sign positive at the leading lag.

### H4 — Sentiment merely reflects price rather than predicting it *(the important one)*
- **Test:** two HAC regressions on the same weekly panel:
  - **PREDICT:** `return[t] ~ attention[t-1]`
  - **REFLECT:** `attention[t] ~ return[t-1]`
  plus the contemporaneous correlation with both a naive and an autocorrelation-corrected p.
- **Discriminates by:** *asymmetry of the two directions on identical data*. This is a
  symmetric test — neither direction is privileged by construction — so whichever wins, wins
  honestly.
- **Falsifier for "predicts":** `|t_predict| <= |t_reflect|`, or `p_predict >= 0.05`.
- **Vocabulary:** "the forward link is indistinguishable from zero; the backward link is
  larger, though also not significant. On this evidence attention **reflects**."

**Why "it reflects" is a success, by construction.** The test is pre-registered with
`record_hypothesis` *before* it runs, with a machine-checkable falsifier. The harness then
reports the verdict against the pre-registration, whatever the narrative says — that machinery
already exists. So the demo does not need the answer to be "predicts". It needs the answer to
be *earned*. A system that pre-registers a hypothesis, tests it symmetrically, and reports
"refuted" is demonstrating the product. A system that only ever reports confirmations is
demonstrating a bug.

---

## 5. Proof of concept — what actually ran

`poc.py`, run on the venv Python. Every number below came out of a real fetch.
Full transcript in `poc_output.txt`.

### The capex series is real
```
companies: AMZN, GOOGL, META, MSFT
quarterly observations: 251, 2008-06-30 .. 2026-06-30
quarters with all 4 filers present: 46 (2014Q4 .. 2026Q2)
publication lag: median 29 days, p90 36
aggregate capex 2026Q2: $165.1bn   4q ago: $88.2bn   YoY +87.0%
```

### H1 — capex does NOT lead. It lags.
```
H1 hyperscaler capex YoY   best lead -1 q   r=+0.482   p_naive=0.0014   p_eff=0.082
  lead profile:  -4:+0.39  -3:+0.42  -2:+0.41  -1:+0.48  +0:+0.48  +1:+0.42
                 +2:+0.22  +3:-0.02  +4:-0.15
```
The correlation peaks at **lead −1 and 0** and decays to zero by +3. Capex is
**coincident-to-lagging**, not leading. H1's forecast-useful form is refuted on its own data.

And note `p_naive = 0.0014` vs `p_eff = 0.082`: the effective sample size is **14, from
n = 41**. The naive p-value is off by a factor of ~60. This single line is the best available
demonstration of why a correlation printer is not a research engine.

### H2 vs H1 — capex survives, realised pricing power does not
```
ip_yoy ~ capex      beta=+0.077  HAC se=0.027  t=+2.82  p=0.008  R2=0.226  n=42
ip_yoy ~ ppi_semi   beta=-0.008  HAC se=0.269  t=-0.03  p=0.977  R2=0.000  n=42
ip_yoy ~ nasdaq100  beta=+0.038  HAC se=0.038  t=+0.98  p=0.331  R2=0.020  n=42
```
Contemporaneously, capex wins. **But** the only series with a genuine *forward* lead that
survives the autocorrelation correction is the equity index:
```
ctrl NASDAQ100 YoY   best lead +1 q   r=+0.504   p_naive=0.0000   p_eff=0.022
```
Read together: capex moves *with* semiconductor output, while the market moves *before* it.
That is evidence for H2 over H1 — and it is a much more interesting sentence than either
hypothesis alone.

### H3 — input prices lead, with the negative sign a supply story predicts
```
H3 PPI electric power YoY   best lead +2 q   r=-0.446   p_naive=0.0000   p_eff=0.045
H3 PPI silicon YoY          best lead +2 q   r=-0.202   p_naive=0.0112   p_eff=0.278
H3 copper price YoY         best lead -4 q   r=-0.223   p_naive=0.0105   p_eff=0.344
```
Electric power survives the correction (p_eff 0.045) at a +2-quarter lead with a negative
sign — the supply-constraint pattern. Silicon and copper do not survive. So H3 is *partially*
supported, by exactly one input, and the honest report says which one.

### H4 — attention reflects. It does not predict.
```
Nvidia                   n=243 weeks
   PREDICT  att[t-1]->ret[t]:  beta=+0.0034  t=+0.62  p=0.538  R2=0.0012
   REFLECT  ret[t-1]->att[t]:  beta=+0.7439  t=+1.47  p=0.143  R2=0.0052
TSMC                     PREDICT t=-0.30 / REFLECT t=+1.25
Artificial_intelligence  PREDICT t=+0.44 / REFLECT t=+1.12
```
Three independent attention series, same verdict every time: the backward link is larger than
the forward link, and the forward link is indistinguishable from zero (R² ≈ 0.001). Attention
**reflects**. Consistent, replicated, and exactly what the vision predicted.

### Regime change is real and measurable
```
pre-2023  (pre-LLM capex cycle)   n=28  beta=+0.050  t=+1.69  p=0.102  R2=0.079
2023+     (AI capex cycle)        n=14  beta=+0.107  t=+6.43  p=0.000  R2=0.624
```
The capex↔output relationship **more than doubled in strength** and went from
non-significant to highly significant. A model fit on the full history systematically
under-weights the current regime — and 14 quarters is far too few to trust the new one.
That is a drift-detection finding with a number attached, produced without a drift detector.

### Out of sample, none of it beats persistence
```
test quarters: 20 (expanding window, refit each step)
RMSE  model=0.0486   persistence(last ip_yoy)=0.0392   constant(train mean)=0.0441
model beats BOTH baselines out-of-sample: NO
Diebold-Mariano-ish t vs persistence: +1.46  (|t|<2 => not distinguishable from noise)
```
The multi-source model is **worse** than "assume next quarter looks like this quarter" — and
even that difference is not statistically distinguishable from noise. This is the honest null,
and it arrived by itself.

### What surprised me

1. **Amazon silently changed its XBRL tag.** AMZN reports capex under
   `PaymentsToAcquirePropertyPlantAndEquipment` through 2017-03-31, then switches to
   `PaymentsToAcquireProductiveAssets`. A pipeline keyed on one concept **loses a filer for
   nine years and never errors** — it just returns a shorter series. This is the exact
   silent-drop failure the vision says a research engine must catch. First run of the PoC:
   10 complete quarters. After the fallback: 46.

2. **I introduced look-ahead myself, and measured it.** SEC's `frame` field looked like the
   clean way to key quarters. It is not: SEC assigns the frame tag to the *restated
   comparative in next year's 10-Q*, not the first print. Filtering on `frame` moved the
   median publication lag from **26 days to 390** — twelve months of look-ahead, in one
   innocuous-looking filter. Verified directly: 2025-03-31 capex was first filed 2025-04-30
   with `frame: None`, and the identical value filed 2026-04-29 carries `frame: CY2025Q1`.

3. **Capex is fiscal-YTD cumulative.** Q1 is 3 months, Q2 is 6, Q3 is 9, the 10-K is 12. Take
   only ~91-day facts and you get a ragged panel with 3 overlapping quarters. De-cumulating
   within each fiscal-year group is what turns it into a series.

4. **Capex is never restated.** 0 of 42 quarters changed between first print and latest print.
   So capex leakage is purely about *timing*, while macro leakage is about *revision*. Two
   different problems that get called the same thing.

5. **Stooq is dead, and Yahoo works but must not be used.** The two sources every free finance
   tutorial reaches for are, respectively, blocked for everyone but Bing and Google, and
   `Disallow: /`. The convenient answer is the one that fails the integrity test.

6. **Level revisions overstate the point-in-time problem.** GDPC1's 8.70% mean level revision
   is mostly a base-year rebasing. The growth-rate revision is 0.11 pp. If you quote the level
   number on stage, a sharp investor will take the demo apart.

---

## 6. The honest-null script

*Delivered after the walk-forward panel resolves. These are the actual numbers.*

> **Labrynn — Signal: `semiconductor-output-direction` — status: NOT PROMOTED**
>
> I pre-registered four hypotheses before testing any of them, and I want to give you the
> verdicts in the order they were falsified.
>
> The one I expected to hold was that AI capital expenditure drives semiconductor demand. On
> point-in-time filings from Microsoft, Alphabet, Amazon and Meta — 46 quarters where all four
> report — the association is real: correlation 0.48, coefficient 0.077, HAC t-statistic 2.82.
> In-sample, that is a result.
>
> But the correlation peaks at a lead of **minus one quarter**. Capex does not arrive before
> semiconductor output; it arrives alongside it and slightly after. So the hypothesis is
> associated with the data and refuted as a *driver*. I have recorded it as refuted, with the
> lead profile as the evidence.
>
> I also have to correct my own significance. Both series are heavily autocorrelated. The
> naive p-value is 0.0014. The effective sample size is 14 observations, not 41, and the
> corrected p-value is 0.082. So the in-sample result I just quoted you is not significant at
> the 5% level either. I would rather tell you that than let you carry the 0.0014.
>
> The rival hypothesis did better. The only series that genuinely *leads* semiconductor output
> and survives the correction is the equity index — one quarter ahead, correlation 0.50,
> corrected p-value 0.022. The market prices the cycle before the fabs run it. That is
> evidence for "expected earnings" over "capex drives demand", and it was not what I set out
> to show.
>
> On inputs, one of three survived: industrial electric power prices, leading by two quarters
> with a negative sign — the pattern a supply-constraint story predicts. Silicon and copper
> did not survive. I am not going to report three input-price findings when I have one.
>
> On sentiment, I tested prediction and reflection symmetrically on the same weekly data,
> across three independent attention series. Every one gives the same answer: the forward link
> from attention to return is indistinguishable from zero — R-squared of one one-thousandth —
> while the backward link, return to attention, is larger. Attention reflects price. It does
> not lead it. I would not have been able to tell you that from a correlation matrix, because
> the contemporaneous correlation is 0.03 and looks like nothing.
>
> Then I put all of it into a walk-forward test. Expanding window, refit every quarter, capex
> lagged so nothing sees its own future, twenty out-of-sample quarters. Root-mean-square error
> of 0.0486. A model that simply assumes next quarter looks like this quarter scores 0.0392.
> **The combined model is worse than persistence** — and the difference has a t-statistic of
> 1.46, which means it is not even reliably worse.
>
> So I am not promoting this signal. It stays in the research program as tested-and-rejected,
> with the data, the code, and the reasons.
>
> One thing I would want you to look at. The capex relationship is not stable. Before 2023 the
> coefficient is 0.050 and not significant. From 2023 it is 0.107 with a t of 6.4 and an
> R-squared of 0.62. The relationship did not fail — it *changed*, and it changed at exactly
> the point the AI capex cycle began. Fourteen quarters is not enough to trust it, so I am not
> going to build on it yet. But that is what I would investigate next, and I have written it
> into the program with the reason.

**Why this beats a confident number.** Anyone can produce 0.62 R². What no coding agent
produces is a system that pre-registered its falsifier, corrected its own p-value downward,
reported that its favourite hypothesis lost to a rival it did not favour, refused to promote
its own signal, and left a dated, reasoned next step. The number is not the asset. The
**verdict with its evidence** is the asset — and it is the thing that is still worth something
in six months.

Closing line: *"You have just watched a research program fail to find a signal, correctly. If
it had found one, you would have no way to know whether to believe it. That is what you are
buying."*

---

## 7. What would embarrass this demo

| # | Failure mode | Real? | How the demo survives it |
|---|---|---|---|
| 1 | **A source 403s or hangs on stage.** Stooq, AAII, LME, Reddit and MarketWatch all refused. GDELT TLS-timed-out on three separate rounds. ALFRED's `vintage_date` failed **31/31** on the demo's own target series. | **Measured** | Every byte the demo shows is **pre-fetched and hashed into the workspace before the room**. The live fetch is a *scheduled refresh with a visible freshness stamp*, not a load-bearing step. The vision already demands a freshness field — use it. Never run ALFRED or GDELT live. |
| 1b | **"Your backtest isn't point-in-time after all."** The capex side is (SEC `filed` dates). The **target** side is not — no working free vintage source for `IPG3344S` was found. | **Measured, and unresolved** | Test the FRED REST API with a free key *before* the demo. If it works, the hole closes. If it does not, say so on the slide and size the bias rather than claiming a cleanliness you did not verify. This is the one open item that could turn an honest demo into a false claim. |
| 2 | **A ToS violation is spotted.** Yahoo works perfectly and is `Disallow: /`. Someone in the room will know. | **Measured** | Yahoo is not in the demo. Put the licence column *on the slide*, including the two amber rows (FRED's Nasdaq-copyrighted index; GDELT's grey commercial position). Volunteering the constraint converts an attack into a credential. |
| 3 | **Look-ahead.** I injected 12 months of it with one plausible filter and only caught it because the publication lag looked wrong. | **Happened, in this study** | Ship the check, not the fix: a **publication-lag assertion** on every feature (`median(filed − period_end) < 60 days`) that fails loudly. Show the failing version and the passing version — the A/B is more convincing than the clean result. |
| 4 | **A naive p-value.** `p=0.0014` on n=41 with n_eff=14. | **Measured** | Never report a p without the effective sample size beside it. Make the correction visible on the slide; the factor-of-60 gap *is* the demo. |
| 5 | **Trend-following-trend.** Capex, semi output and Nasdaq all rose together 2023–2026; any two of them correlate. | **Real** | Everything is tested on YoY/log-diff transforms, never levels. Add an explicit control: report the same test on shuffled-block surrogates, and report the regime split (§5) which *shows* the relationship is not stable — which is the anti-spurious argument. |
| 6 | **Silent schema drift.** Amazon's XBRL tag change loses a filer for nine years with no error. | **Measured** | Every pipeline asserts **expected panel completeness** (`4 filers × N quarters`) and fails when coverage drops. A pipeline that returns fewer rows than last run must raise, not shrug. |
| 7 | **"You only have 46 quarters."** Correct, and 14 in the current regime. | **Real** | Say it first. Quote n and n_eff every time. The demo's claim is not statistical power; it is *method*. A system that knows it has 14 usable observations is the product. |
| 8 | **"This is just a backtest."** | **Real** | It is explicitly not: the headline result is a **failure** to beat persistence out of sample. The demo has no P&L curve, no Sharpe, no returns. Refusing to show one is the positioning. |
| 9 | **Rate limits mid-demo.** GDELT: one request per 5 seconds, 429 measured. SEC asks for 10 req/s and a contact UA. Census/EIA return "Missing Key". | **Measured** | Rate-limit and backoff in the ingestion layer, keys in config, and **cache-first** so a demo run makes zero required network calls. Fix the SEC User-Agent before this is a product. |
| 10 | **Format change.** OECD serves `application/vnd.sdmx.data+csv`; Alpha Vantage serves `application/x-download`. Both are rejected by `acquire` today. | **Measured** | A source's content-type and column set are part of its contract: hash the header row, alert on change. Two entries in `_TYPE_SUFFIX` close today's gap. |
| 11 | **The signal is stale and shown as current.** VISION names this as the defect class this codebase keeps making. | **Real** | Freshness and evidence count are mandatory fields on every signal render. A signal past its cadence renders as STALE, not as its last value. |
| 12 | **"Your sentiment isn't sentiment."** Wikipedia pageviews measure attention, not tone. | **Fair hit** | Concede it in the first sentence and make it the point: licensed sentiment is a paid product, the free substitute is attention, and the *answer does not change* — attention reflects, and tone would have to clear a bar attention already fails. |

**The one thing that would genuinely sink it:** presenting any of this as a prediction. The
data supports "we built a research system that tested four hypotheses and rejected three."
It does not support "we forecast semiconductors." The positioning in VISION.md is not
marketing caution — it is the only claim the evidence actually carries.

---

## Bottom line

**Buildable.** On FRED + ALFRED + SEC XBRL + Wikimedia — all free, all keyless, three of the
four public domain and the fourth CC0. Census and EIA add coverage for a free key.

**Not buildable as imagined:** sentiment. Free news/social tone is either blocked, keyed,
non-commercial, or unreliable. The substitute (public attention + filing language) is honest,
differentiated, and answers the question the vision cares about.

**Do not build on:** Stooq (blocked), Yahoo (`Disallow: /`), SIA/WSTS (paid), Reddit (closed).

**Biggest missing piece in the codebase:** `Provenance` has no as-of/knowable-from field, so
nothing downstream can enforce point-in-time correctness. Everything else on the gap list
follows from that one.

**The one thing to check before building:** ALFRED's `vintage_date` works for GDPC1 and fails
31/31 on `IPG3344S` — the demo's own target. Try the FRED REST API with a free key. Until that
is answered, the demo's capex inputs are point-in-time and its target is not, and the write-up
must say so.
