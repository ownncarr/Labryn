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

Taken 2026-10-05 against start commit `f33c330`, `backend/.venv`. `__pycache__`
cleared first. Gate 1 green (7 passed) before the first edit. Baseline for this
charter's modules — `test_acquire_guards`, `test_browser`,
`test_dataset_combine`, `test_capabilities`, `test_acquired_is_not_invented`,
`test_dataset_foundry` — **159 passed**.

Red baseline derived in a detached worktree at `f33c330`, which has no
`frontend/node_modules`: a worktree **attributes** a red, it cannot count one,
so only the new file was run there. `tests/test_the_route_with_no_caller.py` at
the start commit: **14 failed, 5 passed**. The five that pass are the mutation
guards and the never-sought direction — they must be green before AND after,
and two of them (`a key that identifies nothing still cannot fan out`, `a gated
response may still buy a browser`) are the only defence that the two widened
guards did not lose their refusal.

Two live findings, recorded because they cost real time. The probe host must
RESOLVE even when every response is mocked: `_check_url` does a real
`getaddrinfo` before any transport is reached, so a made-up subdomain fails
twelve tests on the guard rather than on the defect. And `wt.project_root`
reads `settings.WORKSPACE_ROOT` rather than a module constant, so the patch
target is `wt.settings.WORKSPACE_ROOT`. Nothing in the new file requests a real
host; `httpbin.org/deny` is in the register's `NEVER_FETCH` set and is not named
anywhere in this charter.

## WHAT A MULTI-SOURCE REQUEST NOW PRODUCES

The survey's run 3 acquired both real sources and then died twice on things this
repository already knew how to do. Both walls are gone, and the shape behind
them — a panel — can now be built at all:

* `fetch_api` on a bulk ZIP stores **the data member**, chosen by `_pick_member`,
  with the provenance record keyed to the file that is on disk.
* `profile_dataset` and `inspect_rows` clear a title banner and **say which
  lines went**, so `ParserError: Expected 3 fields in line 5, saw 72` is a
  recovered read instead of a dead end.
* `dataset_combine` joins on **(entity, period)** — a composite key, grown by
  evidence and then minimised — so the frame keeps its time axis instead of
  carrying one mean per entity across every year.
* `DatasetSynthesisEngine` no longer reads its own `.provenance.json` as the
  base frame, so a Forge measurement measures the sources.
* A query-dropping redirect is reported **on the success path**, which is where
  the measured failure was.

## DISPOSITIONS — one line per ranked item, and which of the three it is

### 1. `fetch_api` to `profile_dataset` had no `_pick_member`, no `_trim_preamble` — FIXED

Two landings, as Q1 predicted, and the prediction's reasoning is what put them
in different places. The unpack is at **acquisition**
(`capabilities._external_api_fetch`, immediately before `record_provenance`,
exactly where `download` does it) because `record_provenance` keys the sidecar
by **file name**: unpacking at read time would leave the record pointing at an
archive no longer on disk, and the source would lose its citation. The preamble
retry is at **read** (`capabilities._profile_dataset` and `_inspect_rows`),
because `fetch_api` must not parse — its own docstring says "this capability
must not be able to report a figure".

`sizeBytes` and `sha256` still describe the archive that was fetched, which is
`download`'s own choice for the same reason. `note` says an archive was opened
and which member came out. Three states on the read: `preambleDropped` with the
lines when a banner went, absent when the first read worked, an exception when
the file is not a table — and the mutation test asserts the publisher's bytes
are untouched in that last case.

### 2. `discover_sources` ingested `.provenance.json` — FIXED

One line, `not p.name.startswith(".")`. The comment now carries the measured
consequence rather than the rule alone. `sources.list_sources` had the rule
written down; this was the second listing that needed it.

### 3. `dataset_combine` could not key on (entity, period) — FIXED, and Q2's prediction held

`_key_quality(base, right, key: str)` now takes one column or several, and
`choose_key` returns a **list, always, even for one column** — a return type
that can express only one answer is how a gap like this survives a rewrite.
Composites are tried only when **no single column identifies rows**, so every
existing single-key decision is unchanged.

The composite is **grown greedily and then minimised**, and the prediction is
why: enumerating subsets joins correctly and reports a key with a passenger
column in it. Every added column must strictly reduce duplicates, and a
backward pass drops anything the key stays unique without — because the seed is
chosen before the key is known and can itself be the passenger.
`MAX_KEY_COLUMNS = 4`: wider than that is not a key, it is the row.

**The disclosure is part of the fix**, as the brief required. The rollup
decision now names the depth of the collapse ("up to 4 rows share one
'swingle' there"), the columns that stopped varying, and a `remedy` naming the
edit that would make the join possible. "rolled up to one row per 'Code'" is
honest and nobody reads it as "I collapsed your time axis".

Three assertions in `tests/test_dataset_combine.py` moved from `== "sku"` to
`== ["sku"]`. Nothing else in that file changed.

### 4. Nothing compared `url` to `finalUrl` — FIXED, and Q3's prediction held: bare inequality was too noisy

`browser._dropped_query` compares **query parameter names only**: what the
request asked with, minus what the final address kept. A trailing slash, a
case-folded host and a `utm_` strip are all `url != finalUrl` and none of them
makes a failed search read as a successful one. `RenderedPage.redirect` carries
it, `to_dict` ships it, `read_page` puts it in `problem`, and `links_on_page`
attaches it to **every** note through one local `_note` — including the success
path, which is where the measured failure was: the catalog redirect returned
twenty-two real data links off the homepage.

`_also()` was added in `acquire.py` because three sites assigned `problem`
directly and the last one won. "The address that answered is not the one asked
for" and "the text was cut" are both true of one read.

### 5. L3 could not be requested; its trigger missed every dashboard — PARTLY FIXED, one half REFUSED with evidence, one half a PRODUCT DECISION

Fixed, in the direction that was costing: `_looks_like_shell` returns `""` for a
payload carrying **neither** document markup nor a JS-app marker, so the
measured Chromium launch against a 321-character XML response does not happen.
Strictly narrower — a payload with either marker escalates exactly as before,
and the mutation test holds that line.

Fixed, requestability: `render` now threads `capabilities._page_open` to
`acquire.open_page` to `links_on_page` to
`browser.fetch_page(force_browser=)`, described in the capability's
`input_schema`, off by default. The rendered level is reachable today through
the capability registry and the pipeline path.

**REFUSED, with evidence: the heuristic cannot be fixed.** It fired 0 of 3 on
real server-rendered dashboards because all three serve plenty of text while
the DATA arrives by XHR. No test over the served text can see that — the text
is real. Widening the length threshold buys a browser launch on every short
page and still misses all three. The honest trigger is the one now built: the
CALLER, who has just read "found no downloadable data files on it", asks for
the render. That is stated in `_looks_like_shell`'s own docstring so the next
reader does not try to tune the number.

**PRODUCT DECISION, for the seat holding `agent_loop.py`:** the MODEL still
cannot ask. Verbatim patch below.

### 6. Every escalation cost two full HTTP fetches — FIXED for `read_page`; the `Retry-After` half REFUSED with evidence

`read_page` now escalates with `browser.fetch_page(url, force_browser=True)`,
which skips the cheap path entirely — the bytes are already in memory. One call
site closes this and the "force_browser has no caller" half of item 5.

And a 5xx no longer buys a browser at all: `_gate_error` carries `status` on the
exception (rather than leaving the number to be read back out of prose, which is
how a message edit becomes a behaviour change) and `fetch_page` returns without
launching Chromium on 500-599, saying so in `escalation`. **403 and 429
deliberately still escalate** — a bot wall is the one wall a real browser is
for, and the mutation test `a gated response may still buy a browser` is what
stops a later cost fix from quietly removing that.

**REFUSED: `Retry-After` outside the Playwright path.** `_fetch_httpx` already
honours it, once, for a 429, bounded by `MAX_RETRY_AFTER_SEC`. The cheap path
has its own and it is correct; nothing was added. A second backoff beside it
would be the two-copies defect in the one place politeness has to be
single-valued.

### 7. `fetch_api` stored an archive without unpacking — FIXED, same landing as item 1.

### 8. The content-type refusal named an edit already made — FIXED

`_format_advice(url)` reads the query string and says so. A refusal names the
edit that would lift it, and an edit already in the address is not one. It
infers nothing about the platform: the sentence states what the request asked
for and that the answer did not match, which is a fact about the two strings in
hand. The no-parameter case is byte-identical to what it always said.

### 9. The futility brake asserted a diagnosis it did not measure — PRODUCT DECISION, patch below (`recovery.py` is not this charter's)

### Also fixed, found while wiring item 5

"This page has no data" and "this page's data arrives by XHR" were the same
sentence. `_after_scrolling` ALREADY opens a real browser session and scrolls,
on exactly the path that reports failure — and the note it fed named the FIRST
read's `method`, so a page that HAD been rendered in Chromium and scrolled
reported "(httpx)". It now returns what it did as a third value and the note
says it; when no browser ran, the note says that instead, in words.

## REFUSED, AND WHY

* **L4 (screenshot, accessibility tree, layout).** Out of scope by the brief,
  and genuinely absent rather than unreached. Nothing was stubbed toward it.
* **Per-cell provenance.** The brief's own constraint settles it: three
  unrelated types already carry the name `Provenance` and a fourth must not be
  added without saying which notion is meant. Nothing here adds one. The notion
  this charter touched is `acquire.Provenance`, a FETCH RECORD, and the only
  change to it is that the record now names the file the unpack produced
  instead of an archive that was deleted. No new type, no new field, no fourth
  `Provenance`.
* **Catalog APIs (survey item 7).** CKAN, Socrata, Zenodo, Figshare and DataCite
  are a new capability, not a route with no caller. It is the one item on the
  list that is a build, and the run rule says nothing new is attempted until the
  wiring is done and verified. Not started.
* **`run_python` as an unrecorded acquisition door (survey item 8).**
  `sandbox.py` is not this charter's file, and the fix is a policy decision
  about whether the sandbox may reach the network at all. That is the user's.
* **No completeness notion (survey item 10).** The evidence map is
  `objective.py` / `scout_contract.py`, held by the CONTRACT seat.
* **Widening anything.** `robots_check`, the route guard, the SSRF and redirect
  guards, `_check_url` and `MIN_KEY_OVERLAP` are untouched. The two guards that
  did widen — the key check and the shell detector — each carry a mutation test
  in the REFUSING direction, and both were green at the start commit, so
  neither is a test written to pass.

## PATCHES FOR SEATS THAT OWN THE FILE

### A. `agent_loop.py` — let the model ask for a render (three edits)

The engine side is done and off by default; this is the last inch. An argument
the model cannot see is an argument with no caller, one layer up.

Inside the `open_page` branch (around line 16924):

    out = acquire.open_page(url, pid, render=bool(action.get("render")))

In `ACTION_SCHEMA["properties"]`, beside `offset`:

    # THE RENDERED LEVEL, REQUESTABLE. `browser.fetch_page(force_browser=True)`
    # worked and had no caller: no tool argument, no API field, no engine. The
    # only thing that could choose Chromium was a text-length heuristic,
    # measured firing 0 of 3 on real server-rendered dashboards -- they serve
    # plenty of text while the DATA arrives by XHR, which no test over that
    # text can see. The caller who has just read "found no downloadable data
    # files on it" is the one who knows to try.
    "render": {
        "type": "boolean",
        "description": (
            "open_page: open it in a real browser instead of a plain fetch. Ask for "
            "it when a plain read of a page that should list data came back with "
            "none. It costs a browser launch."
        ),
    },

And the catalogue line (around 2929):

    "  open_page(url, render)        — YOU KNOW THE PUBLISHER, NOT THE FILE. It reads the "
    "page's own HTML table and shows you the rows that are on it, downloading nothing "
    "else. This is the door when a statistics agency has the number on a page and you "
    "cannot see a download link. If it reports no data files and the page is a dashboard "
    "or a dataset listing, call it again with render=true: a page whose rows arrive by "
    "XHR serves real text, so nothing about the text it served says the rows are missing",

### B. `recovery.py:431-434` — stop asserting a measurement nobody took

Twice in the survey this refusal steered a run away from the only fix
available: run 1's working URL was a different argument shape, and run 3's file
needed four lines trimmed. "Two shapes failed, a third probably will" is true.
"The arguments are not the problem" is a claim ABOUT the arguments, and nothing
measured them.

    f"NOT RUN. {tool} has failed {len(shapes)} DIFFERENT ways this run "
    f"({', '.join(classes)}; steps {', '.join(str(s) for s in steps)}), each "
    "time with different arguments. Two corrections that both failed make a "
    "third unlikely to pay for itself AND IT STILL COSTS YOU A STEP — but "
    "nothing here has measured the arguments, so if you have NEW evidence "
    "about them (a URL shape the publisher documents, a format the response "
    "named, a file that needs its header found), say what it is and use it."
    f"\nWhat failed last time: "

The brake keeps its threshold, its measured 13-refusals-0-successes replay and
its step cost. What goes is the one sentence that is a diagnosis rather than a
count.

## WHAT I WOULD MEASURE NEXT, for the seat that runs the field task

Rerun the survey's three-run multi-source prompt unchanged. The thing to read
is not whether it finishes: it is whether the frame it builds keeps its period
axis, and whether `satisfied_features` is still matched against a column of
hashes. Item 2 was the one that made every Forge number meaningless, so it is
the one whose fix has to show up in a measurement rather than in a test.

## ONE SHARED-TREE ACCIDENT, RECORDED BECAUSE THE RECORD IS NOW WRONG

`backend/app/engines/acquire.py` carries this charter's changes
(`force_browser=True` in `read_page`, `_dropped_query` read into `problem`,
`_also`, `render=`, `_after_scrolling`'s third return value, `_note`) and they
are committed under **`db295f8`, another seat's commit**, whose message is about
`_persist_step` in `agent_loop.py` and says nothing about any of this. Several
seats stage in one checkout; a concurrent commit took the file with my edits in
it. Nothing was lost — every change is verified present in HEAD and the tests
are green — but anyone reading `git log -- acquire.py` to find out why
`read_page` forces a render will land on the wrong message.

Not rewritten: history in a shared tree is not mine to move. The standing rule
earns another line of evidence — `git commit -- <explicit paths>`, never
`git add -A`, and a `git status` taken a minute ago is already stale.

## FINAL VERIFICATION, with every non-green test attributed

The blast radius was taken by grep rather than by test name: **every one of the
109 test files that mentions `acquire`, `browser`, `capabilities`,
`dataset_combine` or `dataset_synthesis`**. A keyword selection on test names
would have measured what it happened to match.

    tests/test_the_route_with_no_caller.py   14 failed / 5 passed at f33c330
                                             22 passed here
    the 109-file blast radius                2,525 passed, 3 failed
    gate 1 (3 vocabulary files)              48 passed
    the charter's own modules                175 passed (159 at baseline)

The three failures, each run again in a detached worktree at `f33c330` and
failing **identically** there:

    test_provenance_survives_the_process::test_each_step_carries_only_what_it_added
    test_provenance_survives_the_process::test_a_later_run_does_not_restamp_...
    test_relationships_wiring::test_the_step_ceiling_settles_partially_too

They are another seat's in-flight work in this shared checkout, not this
charter's. Two more — a frontend pipeline-CTA pair and a benchmark-artifact
pair — were seen in the wider name-matched sweep and attributed the same way.

One test of this charter's own broke and was fixed rather than relaxed:
`test_every_seam_key_is_named_where_the_seam_is_described` caught `redirect`
being added to `read_page`'s result and documented in neither the docstring nor
the capability description the model reads. That is the test doing exactly what
it was written for — a key that reaches a caller and is described nowhere is
this charter's own defect, one layer up — and it is the reason the seam is now
named in both places.

## THE WHOLE SUITE, ATTRIBUTED AT BOTH SIDES OF THIS CHARTER

The grep radius above was an argument. This is the measurement, and it was
taken because a whole-suite run that completed after the handback reported
**67 failed, 8,732 passed** — a number that would read as this charter's
damage if nobody split it.

Attribution needs TWO points, not one: a test that fails at the start commit
is not mine, and a test that passes there and fails after me is. So all 67
node ids were run in a detached worktree at **`f33c330`** (before this
charter) and again at **`c2ef3bc`** (after all of it):

    at f33c330   32 failed, 35 passed
    at c2ef3bc   32 failed, 35 passed   <- the SAME 32 node ids

`comm` over the two sorted sets is empty in both directions. **None of the 67
is this charter's**, and this charter fixed none of them either. The 35 that
pass in a worktree and failed in the whole-suite run are order- or
shared-state-dependent, which a worktree cannot reproduce and which is its own
finding for whoever owns them.

### A LIVE REGRESSION THAT IS NOT MINE, AND IS WORTH SOMEBODY'S ATTENTION

About twenty of the 67 are preamble/token-budget assertions, and that was the
first thing to suspect here: this charter edited two MODEL-FACING capability
descriptions (`page_open`, `web_read_page`) and added an `input_schema` entry
for `render`, and the repository runs on **36 tokens of headroom**.

Measured rather than assumed:

    at c2ef3bc (mine)   test_the_preamble_did_not_move -> 2 passed
    at HEAD e598d05     the alpha preamble measures 9254, not 9244 (+10)
                        "The ceiling is 9280, so there are only 36 tokens of
                         headroom and the ceiling test would not have caught
                         this."

**This charter costs the preamble zero tokens** — the capability registry's
descriptions do not reach the alpha preamble, which is built from
`agent_loop`'s own catalogue strings, and those were left alone precisely
because they are not this seat's file (the proposed edit is in the patch
section above, unapplied). The +10 arrived in a commit after `c2ef3bc`. It
leaves **26 tokens of headroom** and its own test says the ceiling test will
not catch the next one.
