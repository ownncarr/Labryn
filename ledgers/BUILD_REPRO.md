# BUILD_REPRO — the paper-reproduction wedge, both ends

BUILDER-6. Base `e3feaa3`. Files touched: `app/engines/acquire.py`,
`app/engines/reproduce.py`, and new test files. `capabilities.py` and
`agent_loop.py` are other builders' — the two patches they need are written out
verbatim at the end of this file and are the ONLY unlanded part of this work.

Justification: FIELD **F2** (both acquisition legs broken) and **H9** (stage 5
strong, stages 1-3 prompt-only or broken).

---

## GATE 3 — THE THREE QUESTIONS, ANSWERED BEFORE THE CODE

### Q1. Delete both benchmarks from the world. Would a real user have filed this?

**The redirect.** User: anyone who pastes a link into a research tool. Workflow:
paste a published URL, get the bytes. The canonical form of most public document
and bulk-data links is a `301` — a `.pdf` that redirects to the extensionless
canonical, a release asset that redirects to object storage, a bulk export that
redirects to a mirror. A fetcher that refuses all of them fails on the ordinary
case, not the edge case. Nothing in this sentence is a benchmark noun; the bug is
"I pasted a working link and the tool said no".

**The tolerance.** User: anyone checking a reported figure against a recomputation.
Workflow: the report says 88.64, my run says 88.638 — same number or not? The
harness answers today with a tolerance the *model* invented, which means the
answer is whatever the model felt like. That is the product's core question being
decided by a guess.

**The requirements scan.** User: "here is a paper, reproduce it." The paper
states, in its own text, where its data and code live — that is what a data
availability statement is for. Reading that out of the text is work the harness
can do and currently asks a model to do by searching the open web instead.

### Q2. What does this still REFUSE?

Each relaxation names what it still refuses:

| relaxed | still refused |
|---|---|
| redirects are now followed | a hop to a private, link-local or non-https address — `_check_url` runs on EVERY hop including the first, as an httpx request event hook, so it also covers the hop httpx itself initiates |
| credentials survive a same-host hop | a caller-supplied header is **deleted** the moment the hop leaves the origin host, and the drop is reported by name. A key never reaches a host the publisher chose. |
| tolerance is derived when none was given | a tolerance is still never widened after a result is in (unchanged), and a *supplied* tolerance wider than the figure's own precision is now **named as a check** — a refusal that did not exist before |
| the scholarly index is still the default search | it now states, on every non-empty result set and not only on an empty one, that it indexes works and cannot return a data file. The tool stops looking like it answered. |

Net: this adds one refusal (over-wide tolerance) and removes none.

### Q3. Would this exist if the model were better?

- Redirect policy: **no** — a better model cannot follow a redirect the client
  refuses to follow. Harness.
- Credential dropping: **no** — a security property may not depend on a model.
  Harness.
- Tolerance from precision: **no** — "half the last written place" is arithmetic.
  Harness. (This is the charter's reject condition being paid off: the engine
  required the model to hand it a number that is computable.)
- `reported_values` / `requirements_from_text`: **partly**. A better model would
  read the paper's figures as well or better. What it would NOT do reliably is
  produce the *same* tolerance twice, or fail to miss the one URL in the data
  availability sentence on the run where its context was full. These are the
  deterministic floor under a reading task, not a replacement for it — and
  FIELD's own table says "which figures a paper claims" is genuinely a reading
  task. They are offered as candidates the model confirms, never as the claim.

### GATE 1 — vocabulary tripwire
Run before the work and after every change. See section 4.

### GATE 2 — two domains sharing no vocabulary
See section 4.

---

## VERIFICATION — naming the code that ran

Working tree, on top of `e3feaa3`, with three other builders' uncommitted
changes also in it. That last fact is why two failures below needed isolating.

| run | result |
|---|---|
| `test_both_ends_of_a_reproduction.py` (mine, new) | 30 passed |
| the vocabulary tripwire + `test_engine_discovery` + `test_reachability` | passed |
| 13 acquisition/reproduction/capability files (`paper_from_a_link`, `paper_to_pipeline`, `capabilities`, `affordances`, `acquired_is_not_invented`, `browser`, `sniff_unlabelled_data`, `sources_provenance`, `provenance_admission`, `ingestion_sources`, `promoted_tools_replay`, `prompt_compression`, `reachability`) | 284 passed, 6 failed |
| 10 further files touching a changed surface (`boundaries`, `rigor`, `signals`, `model_contract`, `gate_laundering`, `gate_numbers_and_blocks`, `graphs_built`, `certification_conjunction`, `a_table_that_contradicts_itself`, `a_refused_address_is_redacted`) | 384 passed |
| `acquire_guards`, `web_knowledge`, `source_nodes`, `credentials`, `every_operation_is_guarded` | 186 passed |
| `reproducing_the_method`, `adjudicate`, `a_reproduction_must_be_adjudicated` | 104 passed |

The six failures, isolated in a detached worktree at `e3feaa3` carrying ONLY
this change:

* `test_prompt_compression::test_every_schema_property_survives_compression` —
  **fails at clean `e3feaa3` with nothing of mine present.** Pre-existing.
* four `test_promoted_tools_replay` cases — **pass at `e3feaa3` + this change
  alone.** Another builder's uncommitted work in the shared tree; the failure
  is a truncated run-record summary, which is not a surface this touches.
* `test_reachability::test_the_engines_carry_no_unreferenced_public_function` —
  **mine, and correct.** `candidate_report` had neither a caller nor a test.
  Fixed by testing it; the point stands and is the same point this whole ledger
  is about.

**NOT RUN: the whole suite in one pass.** Four builders were on the box and it
was taking roughly four hours; two attempts were abandoned. What was run is
every test file that names `acquire`, `reproduce`, `Claim`, `tolerance`,
`web_search`, `httpx.Client`, `download` or `probe`, plus the three gates. A
file outside that set that this change breaks would not have been caught here.

---

## 1. THE REDIRECT DECISION

**`download`'s policy is the correct one. The credentialed fetcher's is wrong,
and its guard is now a property of the header rather than of the request.**

Two sibling acquisition tools held opposite policies. That is not a
disagreement to split the difference on — one of them was refusing fetches
that the other, in the same process, was completing.

Why the refusing one is the wrong one: **the hazard it names is real and it
does not belong to the request.** "A redirect can move a host, and sending a
credential to a host the publisher chose is how a key lands in someone else's
access log" — true, and the reason this code exists. But the thing that must
not travel is the *header*, and the refusal threw away the *fetch*. Following a
redirect while not forwarding a credential to a changed host removes the hazard
and keeps the product. It is what every HTTP client does; `curl` makes you opt
INTO the unsafe version with `--location-trusted`.

Three further facts settled it, all measured:

* The guard fired on requests carrying **no credential at all** — no `headers`,
  no `params` — and the sentence it printed asserted credentials were in
  flight. A guard that cannot tell whether it is guarding anything is not a
  policy.
* `_redirect_host` **had the resolved `Location` in hand**, extracted the host
  for the message, and discarded the target. The information needed to retry
  was computed and thrown away.
* The remediation — *"open the URL yourself and paste the address it settles
  on"* — is an instruction to a human, printed inside an autonomous loop.

### What replaced it

One function, `acquire.redirect_guard`, used through one constructor,
`acquire.http_client`. It is an **httpx request event hook**, not a hop loop,
and that is load-bearing: a hop loop validates only the addresses IT resolves,
so the first request is never checked, and a check over `response.history`
runs after the bytes are already back. A request hook fires once per hop
including the first, before the connection opens. `probe` had already
discovered this shape for the SSRF check; it is now the shape for both rules.

The hook enforces, on every hop:

1. `_check_url` — the one address predicate, unchanged.
2. any header the caller declared as a credential is **deleted** the moment the
   hop leaves the origin host, and the drop is recorded by name so the caller
   can say so when the new host then answers 401.

Host comparison is exact. `pub.example` → `www.pub.example` drops.

**Deliberately not done:** the `Location` URL is sent exactly as the server
wrote it, query string intact. Stripping the query on a host change would break
the commonest bulk-data shape there is — an export that redirects to signed
object storage, where the signature IS the query. The credential this guards is
the one the *caller* holds, which is the one the caller did not choose to give
the second host.

`download`, `_fetch_bytes` and `probe` now all route through it; two
hand-written hop loops are gone. `tests/test_both_ends_of_a_reproduction.py`
asserts structurally that `acquire` opens exactly one httpx client — "the defect
was not the policy, it was that there were two of them."

---

## 2. WHAT MOVED FROM PROMPT TO HARNESS IN STAGES 1-3

| was | is now |
|---|---|
| **the tolerance** — a float the model invented, defaulting to `0.0` (bit-exact equality of a figure a human typed to two decimals) | `Claim.__post_init__` derives it from the figure's own precision when none is given. `88.64 → 0.005`, `330 → 0.5`. The docstring already said this was the definition; the code was asking a model for the answer. |
| **an over-wide tolerance** — invisible | a `consistency_checks` entry naming the band and the values it would accept |
| **which numbers in the document are figures** — read from memory of a document read eight steps ago | `reported_values(text)` → candidates with the year, the citation index, the table number, the version string and everything inside a URL or an identifier filtered out structurally |
| **where a figure sits** | the nearest preceding Table/Figure/Section label, as `source` |
| **where the data and code are** — `web_search`, which is a works index | `requirements_from_text(text)` → the links, DOIs and install lines the document states, classified by the words leading up to each one. A DOI becomes `https://doi.org/…`, which is fetchable without an index. |

What deliberately did **not** move: *which* candidate is one of the paper's
claims, and *what the paper's method for it is*. Those are reading tasks,
FIELD's own table says so, and no regular expression has read a method. The
functions return **candidates**, and the word is in the return type's docstring.

`candidate_report(text)` renders all of it as one block, so the caller that
should put it in front of the model is a one-line change rather than a feature.

Stage 4 (implement) is untouched and still generic `run_python`.
**Stage 5 is untouched.** Agent A's instruction and MASTER's.

---

## 3. WHY THE ENGINE WAS NEVER CALLED — AND WHETHER IT IS FIXED

Of the four failures, this is **"reachable but not found"**. It is not any of
the other three, and each was checked:

* *route absent* — no. `reproduce` is in `ACTION_SCHEMA`'s tool enum, in
  `REQUIRED_ARGS`, and `reproduction_check` is a registered capability.
* *exists but unreachable* — no. `affordances._documents` names `reproduce`
  whenever a document is in the workspace, which is what puts it in
  `reachable_tools`; and the compressed schema keeps every tool callable
  regardless.
* *found but does not survive* — no. `reproduction_check` replays into a saved
  pipeline and `pipeline_engine` refuses a reproduction step that adjudicates
  nothing.

It is the third one, and the cause is the **precondition**, not the route: to
call this tool at all you must first write out the paper's figures, each with
the paper's method, a tolerance and a source, *before computing anything*. That
is a large unaided act of recall against a document read many steps earlier, and
in the one run where a paper was actually in the workspace the budget went to
acquisition instead — three failed fetches, then two searches against a works
index, then "cannot be reproduced".

**Is it fixed? Partly, and here is the honest split.**

Landed, in my files, effective on every path today:

* the acquisition ends no longer burn the step budget before the protocol is
  reachable — which is the larger half of why run 10 never got there;
* the tolerance is no longer something the caller must invent, on **both** call
  sites, because the default lives in the dataclass rather than in each caller
  (it was in neither — both wrote `or 0.0`);
* the extraction exists and is tested.

**Not landed:** nothing yet *calls* `reported_values`, `requirements_from_text`
or `candidate_report`. The call site is one line in `affordances.py` and the
richer version is an argument on the `reproduce` action in `agent_loop.py` —
both other people's files. Until one of those lands, stages 1-3 are harness
that is present and not consulted, which is a smaller version of the same
defect this ledger is about, and it should be said plainly rather than counted
as done.

`tests/test_engine_discovery.py` was **not** changed: this work adds no
capability and changes no capability's answer to the four questions. Adding a
row there for an engine-internal function would make the audit assert something
it cannot see.

---

## 4. THE TWO-DOMAIN PROOF (GATE 2)

Every extraction is asserted twice, on two documents chosen to share no
vocabulary at all:

* **A — a drug trial report.** "Mean reduction in diastolic pressure was 12.40
  mmHg … 188 patients completed follow-up", Table 2, records deposited at a
  registry CSV, `install.packages("coxfit")`, a DOI.
* **B — a bridge fatigue study.** "Peak mid-span deflection reached 4.80 mm
  under a 250 kN axle … survived 2.35 x 10^6 load cycles", Figure 7, gauge
  traces archived at a JSON mirror, solver source released at a forge,
  `pip install fatpack`.

No noun, unit, verb-of-art or number is shared. Both are asserted for: the
figure's derived tolerance, the label it sits under, the year/citation filter,
the data link, the dependency. B additionally proves the exponent path
(`2.35 x 10^6` → 2,350,000 ± 5,000) and the two-links-one-sentence case that A
does not have — which is the case that caught a real defect: sentence-level
cue matching classified B's *code* link as data, and the fix (classify each
link by the words leading up to it) is more general than the test that found
it.

The redirect tests use a third and fourth domain again — a document host
canonicalising a `.pdf`, and an export redirecting to a mirror — with no
network: every hop is an `httpx.MockTransport` response and the address
predicate is stubbed, so the suite runs with the cable out.

**GATE 1**, the vocabulary tripwire, was run before the work and after every
change: green, 7 passed. No paper title, dataset name, repository host or
registry name appears as a literal anywhere in this change — the classifier
uses ordinary English cue words and file suffixes derived from
`acquire.ALLOWED_SUFFIXES`, deliberately not a list of the data hosts that
happen to be popular this year.

---

## 5. WHAT REPRODUCTION STILL CANNOT DO

1. **Nothing calls stages 1-3 yet.** See §3. Two lines in two other builders'
   files, written out in §6.
2. **The credentialed fetcher still holds the old policy.** `capabilities.py`
   is not mine; the patch is in §6 and is the last piece of F2a.
3. **No method is extracted, and none will be by this code.** A claim without
   the paper's method adjudicates as `underspecified`, which is correct and is
   still the model's half of the job.
4. **A figure written in scientific notation loses its precision once it is a
   float.** `tolerance_of_written` gets `2.35 x 10^6` right from the text;
   `tolerance_for` sees `2350000.0` and allows 0.5. It errs strict — towards a
   reported disagreement someone will look at, rather than a false match nobody
   re-examines — and an explicit tolerance still overrides.
5. **A version number is still a figure candidate.** "scikit-learn 0.24" yields
   both a dependency and a reported value of 0.24. Telling them apart needs the
   sentence's intent; both views are returned and the model picks.
6. **A scanned paper yields nothing.** These read text; whether the text layer
   exists is `extract`'s question, and an OCR'd figure arrives with its error
   rate attached but no better precision.
7. **`web_search` is still a works index.** It now says so on every answer
   rather than only on an empty one, and points at the route that works. A
   general web engine remains an operator's `LABRYNN_SEARCH_ENDPOINT` away, and
   a paper whose data is genuinely only findable by open-web search is still out
   of reach.
8. **No engine was added, and stage 4 is still generic.** A reproduction plan —
   "this claim needs that dataset and that library" — is derivable from §2's
   outputs and is not derived. Deliberately: frequency before capability, and
   nothing has measured how often the plan is the missing piece rather than the
   reading.

---

## 6. THE TWO PATCHES THAT ARE NOT MINE TO APPLY

Both are small, both are verbatim, and the work above is tested without them.

### 6a — `capabilities.py`, `_external_api_fetch` (closes F2a)

After the `request_url` block, add:

```python
    # The caller's OWN header keys -- the ones that may hold a credential.
    # `acquire.redirect_guard` sends them to the host in `url` and deletes them
    # on any hop that leaves it, so the redirect can be followed without the
    # key following it. The old branch below refused the fetch instead, and
    # fired on anonymous requests.
    credential_keys = tuple(str(k) for k in (headers or {}))
    dropped: list[str] = []
```

Replace the client construction:

```python
-        with httpx.Client(follow_redirects=False, timeout=acquire.TIMEOUT_SEC) as client:
+        with acquire.http_client(
+            url, credentials=credential_keys, dropped=dropped,
+        ) as client:
```

Delete the whole `if response.status_code in (301, 302, 303, 307, 308):` branch
(21 lines, down to and including its closing `)`).

In the `>= 400` refusal, prepend the dropped-credential explanation, because a
401 from a host the caller never named is otherwise inexplicable:

```python
                        remediation=(
                            (acquire.dropped_note(dropped) + " ") if dropped else ""
                        ) + (
                            "401/403: the credential this node references is missing, wrong or "
                            ...
```

And on the SUCCESS path, append `acquire.dropped_note(dropped)` to the returned
`note` when it is non-empty — a fetch that quietly stopped sending a key is a
fetch whose result may be a public subset of what was asked for.

Notes for whoever applies it: `http_client`'s timeout already defaults to
`acquire.TIMEOUT_SEC`, so the argument is not needed; `_redirect_host` then has
no callers and should go with the branch; `httpx.TooManyRedirects` subclasses
`httpx.HTTPError`, which the existing handler already catches; and the `httpx`
import stays, because the timeout and error handlers still use it.

`tests/test_both_ends_of_a_reproduction.py` covers the policy itself, so this
patch needs one test of its own at most: that an anonymous 301 through
`external_api_fetch` now stores bytes.

### 6b — `affordances.py`, `_documents` (closes the reachability half of H9)

The offer that names `reproduce` currently asks the model to produce claims from
memory. One line puts what the harness already read in front of it:

```python
    from app.engines import reproduce as _reproduce
    candidates = _reproduce.candidate_report(document_text)   # "" when nothing
```

appended to the offer's `text` when non-empty. The block already reads the
workspace's documents for `long_text`, so the text is in hand.

The richer form — a `paper_path` argument on the `reproduce` action, so the
harness extracts on call rather than only in the preamble — is a schema change
in `agent_loop.py` and is a proposal, not a patch: it should be measured
against 6b first, because if naming the candidates is enough then the argument
is a second route to the same place.
