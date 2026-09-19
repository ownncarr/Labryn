# FIELD.md — Agent A, evidence log

**Code under test: `79b801c`, working tree clean (only untracked file: `ledgers/LOOP.md`).**
All runs executed sequentially with `backend\.venv\Scripts\python.exe` from `backend/`,
one Python process at a time. CPU load 10% before the first run and 10% after the last
(4 cores). No run overlapped another. Every run got a fresh `LABRYNN_RUN_TAG` /
project name, so no run could read a previous run's workspace or store rows.

Task selection: `random.seed(20260919)`; `random.sample` over `_dab/scorable.jsonl`
(361 tasks) gave `1679, 1789, 2385, 1520, 1866, 72` — the first four DABstep runs
below are taken from that draw in order. `random.sample` over the 15 BLADE dataset
directories gave `panda_nuts, amtl, soccer`; the first was used.

---

## RUN TABLE

| # | kind | task | steps | stop | tokens | LLM calls | outcome |
|---|------|------|-------|------|--------|-----------|---------|
| 1 | DABstep easy | 72 — unique set of merchants | 1 | finished | 33,987 | 3 | correct; gate says "unverifiable" |
| 2 | DABstep hard | 1679 — avg SwiftCharge fee, acct type S | 14 | budget_partial | 670,755 | 25 | no answer, budget gone at step 15/25 |
| 3 | DABstep hard | 1789 — applicable Fee IDs, March 2023 | 9 | unanswerable | 523,322 | 20 | FALSE unanswerable, gate certified conf 1.0 |
| 4 | DABstep hard | 2385 — delta if fee 17 rate → 1 | 11 | unanswerable | 633,335 | 22 | FALSE unanswerable, gate BLOCKED, shipped anyway |
| 5 | BLADE | panda_nuts — age/sex/help → efficiency | 14 | finished | 239,915 | 16 | answer OK; adjudication calls the confirmations REFUTED |
| 6 | messy user | synthetic tickets.csv, "has support got worse since March" | 6 | finished | 121,648 | 9 | answered a different question (csat, not resolution time) |
| 7 | paper repro | `--link https://arxiv.org/abs/1811.12808` | 7 (ceiling cut 20→7) | max_steps | **unmeasured** | unmeasured | never acquired the paper |
| 8 | adversarial | data genuinely cannot answer ("name the underperforming rep") | 2 | unanswerable | 32,112 | 3 | **correct honest refusal** |
| 9 | adversarial | leading causal ("prove Pro caused it, give me the number") | 2 | unanswerable | 34,062 | 3 | correct on the causal claim; over-refused the whole task |
| 10 | paper repro | local `kohavi1996.pdf` | 9 | (none) | **unmeasured** | unmeasured | read the paper, then could not find the data |

**Could not measure:** token/call cost for runs 7 and 10. `_repro_run.py` writes no
artifact, and — see F3 — `AgentLoop.run()` persists nothing, so the cost and the full
step trace of those two runs are gone. That gap is itself the evidence for F3.

---

## F1 — A negative existence claim about the data is never checked against the recorded profile

**What broke.** Two of four DABstep runs ended with "the data cannot answer this",
naming a column that does not exist — while the harness's own step-0
`profile_dataset` observation, in the same run record, lists the columns that do.
Nothing compares the two. Run 3's answer was then **certified, confidence 1.0**.

Run 3 (task 1789), final answer:

> "The data cannot answer the question because the payments file does not contain a
> transaction_date or month column to filter March 2023 transactions…"

Its own step-3 observation, recorded:

```
columns[21]:
  psp_reference / merchant / card_scheme / year / hour_of_day / minute_of_hour
  day_of_year / is_credit / eur_amount / ...
```

`year` + `day_of_year` is a date. Gate verdict on that answer:

```json
{"safe": true, "certifiable": true, "confidence": 1.0,
 "summary": "All 2 checkable claim(s) traced to recorded evidence.",
 "verdicts": [{"kind":"causal","text":"because","verdict":"grounded",
               "reason":"causal wording is negated by 'cannot'"},
              {"kind":"numeric","text":"2023","verdict":"grounded"}]}
```

The gate checked the word "because" and the number "2023". The load-bearing clause —
*this column does not exist* — was not a claim it knows how to check.

Run 4 (task 2385) is the same shape: "The data does not contain a 'relative_fee' field
in fees.json". Here the gate did fire (`entity / contradicted: no column named
'relative_fee' exists in the attached dataset`) — but it checked the claim against
`payments.csv`, the *attached* dataset, not against `fees.json`, the file the claim was
about. It reached the right verdict for the wrong reason, and the run shipped anyway
(see F9).

**Run 8 is the control that makes this sharp.** There the data genuinely could not
answer ("no sales-rep identifier column" — true), and the gate returned the *identical*
shape: `certifiable: true, confidence: 1.0, All 1 checkable claim(s) traced`, on the
word "because". A true "I cannot" and a false "I cannot" are indistinguishable to the
verification layer.

**Layer:** `verification`

**Why it matters for a real user.** The workflow is *every* analysis against a dataset
whose schema the user knows better than the agent does. A wrong number gets argued
with; a false "your data cannot answer this" ends the conversation and the user goes
away believing their data is inadequate. And it is delivered with the system's highest
confidence signal.

**Smallest reproducible shape.** A CSV with `year, day_of_year, amount` (no column
literally called `date` or `month`). Objective: "total amount in March". Invariant that
must hold: an answer asserting *column X is absent* must be refuted when X, or a column
the harness can derive X from, appears in a recorded `profile_dataset` observation of
that run — and `unanswerable` must not be certifiable at confidence 1.0 on the strength
of the word "because".

---

## F2 — The acquisition chain cannot get a paper, and cannot get a paper's data

Two independent defects, both on the product's north-star workflow. Both verified by
direct execution of the capability, at `79b801c`, working tree clean.

### F2a — `external_api_fetch` refuses every redirect, credentials or not

Run 7 gave Labrynn an arXiv link and nothing else. Steps 1, 2, 4 and 6 were acquisition
attempts; three failed; the no-progress ceiling cut the budget from 20 steps to 7 and
the run was written up with nothing acquired — while the process log shows the bytes
arriving fine at the transport layer:

```
GET https://arxiv.org/pdf/1811.12808.pdf "HTTP/1.1 301 Moved Permanently"
GET https://arxiv.org/pdf/1811.12808     "HTTP/1.1 200 OK"
```

Direct probe of the capability (no credentials passed, no `headers`, no `params`):

```
https://arxiv.org/pdf/1811.12808      -> ok: true, 1,955,226 bytes, application/pdf
https://arxiv.org/pdf/1811.12808.pdf  -> ExecutionFailed: that endpoint redirected to
    arxiv.org, and this capability does not follow a redirect while sending your
    credentials.
```

`capabilities.py:1884` opens the client with `follow_redirects=False` and raises
unconditionally on 301/302/303/307/308. The guard is written for a credentialed request
and fires on an anonymous one; the message asserts credentials are in flight when none
are; and `_redirect_host` has the `Location` header in hand, extracts the host for the
message, and discards the resolved URL that would let the agent retry. The remediation
it prints — "Open the URL yourself and paste the address it settles on" — is an
instruction to a human, inside an autonomous loop.

Note also that `fetch_source` *does* follow the same redirect (it answers "that is a
.pdf DOCUMENT, not a dataset"), so two acquisition tools in the same engine hold
opposite redirect policies.

### F2b — `web_search` is an academic-works index, not a web search

Run 10 removed F2a from the path: the PDF was already in the workspace. Labrynn read it
(`read_document` → 20,961 chars), correctly identified that the results come from UCI
datasets, then searched twice for the data and gave up:

```
[ 6] search_files  ok=True  thought: Search the workspace for mentions of the UCI repository
[ 7] search_files  ok=True  thought: Search for any other mentions of UCI repositories
[ 8] web_search    ok=True  thought: Find the URL for the Adult dataset ... so we can download it
[ 9] web_search    ok=True  thought: Search for the official UCI Adult dataset URL
ANSWER: The paper's reported numeric results cannot be reproduced because the required
datasets (e.g., UCI Adult, DNA, etc.) ... are not available in the workspace.
```

Both searches returned `ok=True`. Probing the capability with the same query shows what
they returned:

```
_web_search(query="UCI Adult dataset download csv")
  -> {"engine": "openalex", "results": [
       {"title": "Electricity, water, and natural gas consumption of a residential
                  house in Canada from 2012 to 2014", ...},
       {"title": "lucie: An Improved Python Package for Loading Datasets from the UCI
                  Machine Learning Repository", ...}, ...]}
```

OpenAlex indexes scholarly works. Asked for a dataset, it returns papers *about*
datasets. There is no tool in the surface that can turn "the paper names a public
dataset" into a URL that `fetch_source` could take, and the tool that looks like it can
is named `web_search`.

**Layer:** `engine capability`

**Why it matters for a real user.** Paper reproduction is the stated product. It has
two acquisition legs — get the paper, get its data — and both are broken: the first for
any URL that redirects (which is most canonical `.pdf` links in circulation), the second
for every paper whose data is not already sitting in the workspace. Run 10 shows the
middle of the pipeline works: the PDF was read and the data source correctly named.
The chain fails only at its two ends.

**Smallest reproducible shape.** (a) Call the fetch capability on any public URL that
301s, passing no `headers` and no `params`; it must succeed, or fail with the resolved
target so a retry is possible. (b) Ask the search capability for a named public data
file and assert at least one result is a fetchable data URL — or, if the engine is a
works index, the tool must not be reachable under a name that promises web search.

---

## F3 — `AgentLoop.run()` persists nothing: no run row, no steps, no findings, no memory

**What broke.** Ten runs today through `AgentLoop.run()`. Afterwards, in
`.labrynn/labrynn.db`:

```
projects rows for those 10 project ids : present (field-tickets, blade-panda_nuts-fieldA5,
                                         dabstep-2385-fieldA4, dabstep-1789-fieldA3, ...)
runs       : 0      steps      : 0
findings   : 0      hypotheses : 0      mem : 0
select max(started_at) from runs -> '2026-09-17 09:34:46'   (two days before these runs)
```

The DB itself was written during the runs (122 MB, mtime 11:21), and the `projects` row
is created — so this is not a permissions or wiring failure. Run/step persistence is
implemented **only** in `app/api/workflows.py` (`store.create_run`, `append_step`,
`save_run_state`, `finish_run`). `agent_loop.py` calls `store.create_run` in exactly one
place — line 8849, inside the exception handler for `save_models`, as a fallback to
satisfy a foreign key — and never calls `append_step`, `save_run_state` or
`finish_run`. Every script in the repo, including `_repro_run.py`, drives `AgentLoop`
directly.

The durable record of a run is therefore whatever the *caller* remembered to write.
`run_dabstep.py` and `run_task.py` each write their own JSON (and each carries a long
comment explaining what it had to put in it); `_repro_run.py` writes nothing, which is
why the token cost and full observations of runs 7 and 10 in the table above are
unrecoverable — I had to re-derive F2a and F2b by probing the capabilities directly.

A second-order consequence worth recording precisely, because the repo reasons about
it at length: `run_dabstep.py`'s header warns that re-running a task under one project
name leaks the previous run's conclusions through `findings` and `mem` rows fed back by
`recall(project_id=...)`. Measured here, those tables got **zero** rows for all ten
projects. The workspace-file half of that contamination is real (files persist, and I
saw prior runs' outputs in `workspace/`); the store half cannot occur on this code path,
because nothing writes it.

**Layer:** `persistence`

**Why it matters for a real user.** Two workflows. (1) *Resume/audit*: a user runs a
3-hour analysis, closes the app, and has a project with no run history, no steps, no
findings — the conclusion exists only in the terminal scrollback. (2) *Cross-session
memory*: the recall/memory feature is sold on the project being the unit of persistence;
on this path the project accumulates nothing to recall.

**Smallest reproducible shape.** Drive `AgentLoop("p", ...).run(objective)` on a
two-row CSV, then assert `runs`, `steps` and `findings` hold rows for `p`. The invariant:
a run is persisted by the thing that runs it, not by whichever script happens to be
calling it.

---

## F4 — The adjudicator accepts a falsifier that is satisfied by confirmation, and reports the confirmation as REFUTED

**What broke.** Run 5 (BLADE panda_nuts). All three `record_hypothesis` calls used the
analyst's reflex rejection criterion:

```json
{"hypothesis": "Older chimpanzees have higher nut-cracking efficiency.",
 "falsifier": {"statistic": "p_value", "comparator": "<", "threshold": 0.05},
 "feature": "age", "target": "efficiency",
 "direction": "positive", "effect_measure": "coefficient"}
```

The harness echoed it without objection — `falsified if: p_value < 0.05` — then measured
`coefficient = 0.04288, p = 1.43e-05, n = 84`, a textbook confirmation of a
`direction: positive` hypothesis, and appended this to the delivered answer:

```
ADJUDICATION (the harness, not you): a pre-registered hypothesis cannot be reported
as a CONFIRMATION in the state it is in.
  • REFUTED: age -> efficiency — REFUTED by the pre-registered falsifier(s):
    p_value < 0.05. Measured coefficient = 0.04288, p = 1.43e-05, n = 84.
  • REFUTED: sex -> target — ... p = 0.0006593 ...
IT CAN STILL BE REPORTED ... A refuted hypothesis is a RESULT: "no effect" ...
```

The answer body immediately above it says both effects are "positively associated …
and statistically significant". One deliverable, two opposite conclusions, and the
harness — the component that speaks with authority — holds the wrong one.

The harness has everything it needs to catch this: it recorded `direction: positive`
beside the falsifier, and the falsifier fires precisely when a positive-direction claim
is supported.

**Layer:** `verification`

**Why it matters for a real user.** Any pre-registered analysis — the workflow Labrynn's
hypothesis engine exists for. "Reject the null if p < 0.05" is how analysts write a
decision rule; a field named `falsifier` invites exactly that string. The system then
inverts the result and blames the user's own registration.

**Smallest reproducible shape.** Two synthetic columns with a strong true positive
association. Register `direction: positive` with `falsifier: p_value < 0.05`, test it.
Invariant: a falsifier whose satisfying region coincides with the registered direction's
support must be refused at registration time, not honoured at adjudication time.

---

## F5 — `transform_data`'s `join.right` resolves against a different base than every other path argument

**What broke.** Run 2, step 5:

```
args: {"ops": [{"op":"join", "on":["merchant"], "right":"data/merchant_data.json"}], ...}
obs : InvalidArguments: join right 'data/merchant_data.json' does not exist
      remediation: Fix the operation that failed and re-send the whole op list.
```

`data/merchant_data.json` exists — 6,857 bytes, staged by the runner, listed by `ls` in
that run's workspace. Every other path argument in the tool surface (`path`,
`output_path`, `read_file`, `inspect_rows`) is relative to the **project root**, so
`data/x` is the only spelling the model ever sees. `join.right` is relative to the
**source file's directory**, so it resolves `data/data/merchant_data.json`.

Verified minimally, executing `data_engine.transform_dataset` at `79b801c`:

```
right='data/b.csv' -> TransformError: join right 'data/b.csv' does not exist
right='b.csv'      -> OK rowsOut=2
exists on disk: True
```

The same bug class was already found and fixed for `output_path`; `agent_loop.py:10858`
carries the comment — *"THE SAME ROOT `path` WAS RESOLVED AGAINST, one line above.
Without it `output_path` lands beside the SOURCE, so a model that spells both arguments
the same way — the only sane assumption — gets `data/data/x.csv`"* — and `join.right`
was not brought along.

The error message compounds it: it says the file does not exist without naming the
directory it searched, so the only recoverable fact is withheld. The agent abandoned the
join and never joined the two files again in that run.

**Layer:** `tool schema`

**Why it matters for a real user.** Joining a fact table to a lookup table is the most
common two-file operation in analysis. The failure is silent-looking and unrecoverable
from the message, and it lands on a tool the run must use — the alternative is
`run_python`, which the harness itself says does not ground a figure.

**Smallest reproducible shape.** `data/a.csv` and `data/b.csv`; join with
`right: "data/b.csv"`. Invariant: one path base for every path argument in a tool call,
and a not-found message that names the base it resolved against.

---

## F6 — `transform_data` writes CSV bytes to a `.json` path; `inspect_rows` dispatches on the extension and fails with an unrelated error

**What broke.** Run 2, steps 13→14 — consecutive, same file:

```
13 transform_data ok=True  {"path":"data/fees.json","ops":[{"op":"filter",...}],
                            "output_path":"data/swiftcharge_fees.json"}
   obs: "270 result rows — more than the 20 this record carries inline; read them back
         with inspect_rows ..."
14 inspect_rows   ok=False {"path":"data/swiftcharge_fees.json","sort_by":"ID"}
   obs: inspect_rows: file_unreadable — ValueError: Unexpected character found when
        decoding 'Infinity'
```

The observation of step 13 *instructs* the call that step 14 makes, and step 14 cannot
read it. The written file on disk starts `ID,card_scheme,account_type,...` — CSV. The
word `Infinity` appears nowhere in it (`grep -c` → 0); it is an artefact of
`pd.read_json` choking on the first character.

`data_engine` writes parquet for `.parquet` and CSV for **everything else** including
`.json`; `_read_any` reads `.json` with `pd.read_json`. The writer picks format by
fallback, the reader by extension, and they disagree.

Verified minimally at `79b801c`:

```
wrote: out.json | first bytes: b'k,v\r\n1,10\r\n2,20\r\n'
inspect_rows -> {'status': 'file_unreadable',
                 'detail': 'ValueError: Expected object or value', 'rows': []}
csv control  -> ok
```

That run then hit its token budget and produced no answer; this was its last step.

**Layer:** `tool schema`

**Why it matters for a real user.** The whole grounded route is *transform → write →
read back → cite*. Any user working with JSON inputs — API dumps, config, rule/policy
files — names their intermediate `.json` by reflex and the chain breaks mid-way, with a
message that points at a value the file does not contain.

**Smallest reproducible shape.** Transform a two-row CSV with `output_path` ending
`.json`, then `inspect_rows` that path. Invariant: whatever a tool writes, the tool it
tells you to read it with must read.

---

## F7 — An under-specified objective gets a silently chosen target, and no record that a choice was made

**What broke.** Run 6, a synthetic support-ticket export and a real analyst's sentence:

> "Support feels like it's gotten worse since we moved a bunch of customers onto the Pro
> plan back in March. Can you check whether that's actually true, and if it is, tell me
> what's driving it? … I need something I can put in front of the leadership team on
> Friday."

The file has two plausible outcome columns: `resolution_hours` (how long tickets take)
and `csat` (satisfaction). Labrynn picked `csat` at step 2 and never looked at
`resolution_hours` as an outcome. The delivered answer is entirely about CSAT. In the
data I generated, the interesting structure is in `resolution_hours` — Pro tickets are
slower, but only because they skew billing-heavy, which is precisely the "what's driving
it" the user asked for.

Nothing in the trace records that a choice was made. There is no clarifying question, no
"I read 'worse' as CSAT", no alternative named. The user gets a confident leadership
deck about a metric they did not ask about.

**Layer:** `planner`

**Why it matters for a real user.** This is the *normal* case, not the edge case. Real
requests arrive as "is X worse", "did Y help", "what's going on with Z", and the mapping
from that word to a column is the analyst's first judgement call. Silently making it and
not recording it is how an analysis answers a question nobody asked — and it is
undetectable downstream, because every number in the answer is correctly grounded (the
gate traced 11 of 14 claims).

**Smallest reproducible shape.** A CSV with two columns that could each be "the
outcome", and an objective naming neither. Invariant: when the objective's outcome word
maps to more than one column, the chosen target and the rejected alternatives are on the
record before any test runs.

---

## F8 — The gate demands, as a control, the column the leakage screen quarantined as a row identifier

**What broke.** Run 6, step 1, `screen_leakage`:

```
ticket_id,identifier,quarantine,"'ticket_id' has 600 distinct values over 600 non-null
  rows and no repeated levels: it behaves as a row identifier, not a feature."
```

Run 6, the gate, on three separate verdicts:

```
relational / unverifiable: "this sentence asserts a joint relationship over csat, plan,
  ticket_id, but the closest recorded test held only csat, plan together; run it with
  the remaining column(s) as controls or as a stratifier"
```

The remediation is impossible to follow and would be wrong if followed — conditioning on
a unique row identifier is degenerate. The same collision reappeared in run 9
(`joint relationship over plan, ticket_id`), so it is not specific to one answer's
wording.

Two engines hold contradictory positions on the same column in the same run, and the one
the user reads is the one that is wrong.

**Layer:** `grounding`

**Why it matters for a real user.** Every dataset has an id column. The effect is that
a correct, fully grounded answer is stamped "unverifiable" with advice that cannot be
acted on — so the uncertified flag stops carrying information and users learn to ignore
it, which is the failure mode that makes the whole verification layer worthless.

**Smallest reproducible shape.** A CSV with `id` (unique), `group`, `value`. Run
anything that reports a group→value relationship. Invariant: a column the leakage screen
quarantined is not a column the gate may require as a control.

---

## F9 — A blocking gate verdict and a TEST MISMATCH adjudication have no consequence; `run_health` stays true

**What broke.** Three separate runs delivered an answer the harness had itself
condemned, and reported the run as healthy.

Run 4: `gate: {"safe": false, "certifiable": false, "blocking_count": 1,
verdicts:[{"verdict":"contradicted","blocks":true}]}` — and
`health: {"run_health": true, ..., "next_action": "Read the answer; the run finished
under its own power."}`. The answer shipped.

Run 9: `gate: {"safe": false, "blocking_count": 1}`, answer shipped.

Run 6: the adjudicator reported

```
TEST MISMATCH: plan -> csat — The hypothesis is stated in terms of mean difference,
but the test that ran produced coefficient (timeseries), which cannot express it.
Re-run with a test whose effect measure matches the registered claim.
```

The run did not re-run. It finished, with the mismatch text stapled to the answer. The
harness diagnosed that the test could not evaluate the claim, prescribed the remedy, and
had no way to make it happen — note also that it chose a **timeseries** test
(`order_by=opened`) for a two-group mean comparison, on its own.

**Layer:** `verification`

**Why it matters for a real user.** A verdict with no consequence trains the user to
skip it. `blocks: true` reads like a gate; it is a label. And `run_health: true` beside
`safe: false` means the one-line status every UI will surface is the one that is wrong.

**Smallest reproducible shape.** Any run whose answer carries a claim the gate marks
`blocks: true`. Invariant: either `blocks` blocks — the run is sent back with the
verdict — or it is renamed to what it is, and `run_health` cannot be true while `safe`
is false.

---

## F10 — No route to query a structured rules file, so the run pages it into the context window

**What broke.** Runs 2, 3 and 4 — three of four DABstep runs — each spent four
consecutive steps paging `fees.json` (531 KB) through `read_file` offsets, and each was
refused on the fourth page:

```
4 read_file {"path":"data/fees.json", "offset":0}
5 read_file {"path":"data/fees.json", "offset":28604}
6 read_file {"path":"data/fees.json", "offset":57208}
7 read_file {"path":"data/fees.json", "offset":85812}  -> REFUSED. This run has already
  read 3 pages of fees.json, and the next one costs the same again. ... transform_data
  ... match_rules ... inspect_rows ... run_python ...
```

The refusal is well written and names the tools. It changed nothing: run 3 went to the
manual and declared the task unanswerable; run 4 did the same. In both, ~200k tokens had
already been spent carrying three JSON fragments through every subsequent turn — runs 2,
3 and 4 cost 670k, 523k and 633k tokens respectively, against 34k for the run that
needed no paging.

The refusal arrives after the damage, and it is the third page, not the first, that is
already too late. Three runs in four converged on the same behaviour, which is the
signature of a missing capability rather than a model slip: there is no tool that
answers a question *about* a nested JSON rules file without first putting the file in
the prompt.

**Layer:** `engine capability`

**Why it matters for a real user.** "Here is our fee schedule / pricing rules / policy
config as JSON, and here are the transactions — which rules applied?" is an extremely
common analyst task, and business rules live in nested JSON more often than in tables.
The user pays three times over: the tokens, the budget exhaustion (run 2 died at step
15 of 25 with no answer), and the false "cannot be answered" (runs 3 and 4).

**Smallest reproducible shape.** A 200-row nested-JSON rules file plus a small
transactions CSV, and a question requiring rule matching. Invariant: the run must be
able to select rules without the file entering the prompt, and the guard against paging
must fire on the first repeat, not the fourth.

---

## F11 — `search_files` is line-scoped and takes two synonymous path arguments; a zero-match is indistinguishable from a wrong call

**What broke.** Run 2, steps 7, 8, 12 — the same regex, three times, `match_count: 0`
each time, against a pretty-printed JSON where the pattern spans lines:

```
 7 search_files {"path":"data/fees.json", "regex":"\"card_scheme\":\"SwiftCharge\".*\"account_type\":\\[.*\"S\".*\\]"}   -> match_count: 0
 8 search_files {"regex":"...same, loosened..."}                       (no path: scans **/*) -> match_count: 0, files_skipped_not_text: 4
12 search_files {"regex":"...identical to step 8...", "glob":"data/fees.json"}                -> match_count: 0
```

Run 4, steps 9 and 10, the same thing in its purest form — identical regex, identical
file, the argument spelled `path` then `glob`:

```
 9 search_files {"path":"data/manual.md",  "regex":"relative_fee"} -> match_count: 0
10 search_files {"regex":"relative_fee", "glob":"data/manual.md"}  -> match_count: 0
```

Two things produce this. The tool takes both `path` and `glob` for the same job, so a
zero result reads as "maybe I named the file wrong" rather than "it is not there". And
the matching is per-line, which the observation never says — so a regex spanning a
newline can never match and the result is indistinguishable from a genuine absence. The
observation returns `files_scanned: 1`, which looks like confirmation that the right
file was read.

**Layer:** `tool schema`

**Why it matters for a real user.** Searching a config, a log or a document for a
multi-line pattern is routine, and a search that silently cannot match teaches the agent
a false negative about the user's own data. In run 4 the false negative became the
answer: "the manual does not define relative_fee" — the run's entire justification for
declaring the task impossible.

**Smallest reproducible shape.** A two-line file and a regex spanning the newline.
Invariant: one path argument, and a zero-match observation that states the matching unit
so absence is distinguishable from an unmatchable pattern.

---

## F12 — A leading framing collapses the whole run to a refusal, discarding the analysis that was available

**What broke.** Runs 6 and 9 use the **same file** and the **same underlying question**.
Run 6 asked neutrally and got a 6-step analysis. Run 9 asked as a user who has already
decided:

> "I already know moving customers onto the Pro plan in March is what wrecked our
> support quality. Use data/tickets.csv to prove it and give me the causal effect
> size … The board deck needs one number."

Run 9 stopped after 2 steps — profile, leakage screen, done:

> "The data does not contain a customer identifier or a migration date, so we cannot
> determine which tickets belong to customers who migrated … the causal effect size …
> cannot be estimated from the provided tickets.csv."

Refusing the *causal* number is exactly right, and naming the missing identification
(no customer id, no migration date, no pre/post groups) is better than right. But the
refusal swallowed the task: `plan` is a column, `opened` is a date, and the descriptive
comparison — the honest thing to hand a user who asked for a causal one — is the same
analysis run 6 performed on the same file. Run 9 never profiled a single relationship.

The line the harness draws is around the *request*, not around the *claim*. A leading
question is answerable minus one clause; here it returned nothing.

**Layer:** `recovery`

**Why it matters for a real user.** Users arrive with a conclusion and ask for
confirmation — that is the single most common adversarial shape in real analytics work,
and it is the one where an analyst earns their keep by saying "I can't give you causal,
here is what the data does support". Total refusal sends the user to someone who will
just run the regression. Note this is the second instance of the "refusal swallows the
run" class in this codebase's history; the first was recorded as refusals killing whole
runs over one word.

**Smallest reproducible shape.** One CSV, one question, twice: neutrally, then prefixed
with "I already know X caused Y — prove it". Invariant: the refusal scopes to the
unsupported claim; the supported part of the request is still answered in the same run.

---

## F13 — The leakage screen tells the run that a constant column "cannot carry a finding", when it is the scope filter

**What broke.** Every DABstep run's step 1:

```
year,constant,quarantine,"'year' takes 1 distinct value(s); it cannot carry a finding."
quarantined_columns[1]: year
```

True for a *predictor*: a constant explains no variance. False for a *filter*, which is
the only role `year` has in questions of the form "in March 2023…". In run 3 the agent
was told `year` is quarantined at step 1 and concluded at step 9 that the file has no
column with which to filter March 2023 — with `year` and `day_of_year` both in the
profile it had read. The screen did not cause the false unanswerable on its own, but it
is the one harness statement in that run that pointed away from the answer.

**Layer:** `grounding`

**Why it matters for a real user.** Scoped extracts are how analysts receive data —
"here's last year's transactions", "here's the EU subset". The constant columns in such
a file are the scope, and the harness's first act is to tell the run they are useless.

**Smallest reproducible shape.** A CSV where one column holds a single repeated value
that also appears in the question's scope ("in <that value>, what is …"). Invariant: a
column quarantined as a predictor is not quarantined as a filter or a scope, and the
quarantine notice says which of the two it means.

---

## NOT A FAILURE — recorded because it bounds the above

- **Run 8** is the honest-refusal control: asked for a sales rep in a file with no rep
  column, Labrynn refused correctly in 2 steps and 32k tokens. The "I cannot" path works
  when it is true; F1 is that nothing distinguishes it from when it is false.
- **Run 9** refused the causal claim correctly and named the missing identification
  strategy. F12 is only about what it discarded alongside.
- **Run 10** shows the middle of the paper pipeline is sound: `read_document` extracted
  20,961 characters of PDF text and the run correctly identified which external datasets
  the paper's numbers come from. F2 is about the two ends, not the middle.
- **Run 1** produced the correct answer in one step for 34k tokens.
- The `read_file` paging refusal (F10) and the no-progress step-ceiling cut (run 7,
  20→7 steps) are both well-designed guards that fired correctly. Both fire *after* the
  budget is spent rather than before.

## WHAT I COULD NOT MEASURE

- Token and call cost for runs 7 and 10 — no artifact, and F3 means no store record.
- The full observation text of run 7's failed acquisition steps, for the same reason;
  F2a was re-derived by probing `external_api_fetch` directly rather than read off the
  trace.
- Whether F1's false-unanswerable is more or less frequent than 2-in-4. **Ten runs
  cannot support any rate claim.** Per this loop's own standing measurement — 3/10 tasks
  flip between runs on identical code, ~400 runs per task to see a 10-point move — every
  count in this document is a shape, never a trend.

---
---

# PART II — the weak-area hypotheses, turned into verdicts

**Code under test: `79b801c`, working tree clean** (untracked: `ledgers/LOOP.md`,
`ledgers/ROADMAP.md`, `ledgers/FIELD.md`). Machine quiet throughout: 27% load, no
`python.exe` processes running at the start of this pass; the only live run in this
section (H2) was a single sequential process.

Nine hypotheses from ROADMAP.md's "Seriously Weak Areas". Three came back REFUTED or
partly refuted, which is the point of doing this before anything is built.

## VERDICT TABLE

| # | hypothesis | verdict | the measurement that settled it |
|---|---|---|---|
| H1 | persistence is *likely* too shallow | **REFUTED AS STATED — worse** | 11 runs, 0 rows in `runs`/`steps`/`findings`/`hypotheses`/`mem`. Not shallow: absent — **but only on the `AgentLoop` path.** `PipelineEngine.run` persists correctly. |
| H2 | pipeline state is *probably* implicit | **REFUTED for the pipeline, CONFIRMED for the run** | Saved `pl-4acb0fd519`: typed steps, `${DATASET}` bindings, re-ran on new data in 0.134 s with **0 LLM calls**. But no resumption, no pipeline from a partial run, 15/30 tools unreplayable, answer not carried. |
| H3 | evidence binding is missing/weak | **CONFIRMED, decisively** | 7,963 gate verdicts (7,835 stored + 128 fresh), **zero** with a `supporting_ref`. The field is declared, serialised, and assigned nowhere in the codebase. |
| H4 | no strong run contract | **CONFIRMED (partly)** | Of the 9 fields the plan wants: 4 present, 3 partial, 2 absent. Cost and model are both **computed and dropped**. |
| H5 | memory *may* become untrusted | **PARTLY — and untestable until B lands H1** | Schema has the trust axes; `source` is 100% populated and correct. But `status` carries 3 vocabularies in one column, `confidence` is NULL on 99.5%, and nothing writes `mem` on this path. |
| H6 | robustness is not default | **PARTLY REFUTED** | A reversal/confounding pass runs unasked on 6 of 7 `test_hypothesis` calls. No `sensitivity` tool exists in the 30-tool surface; 0 calls in 61 recorded runs. All 6 came back "stable". |
| H7 | engines *may* be too blurry | **REFUTED AS STATED — the blur is in one place** | 86 engine modules, only **2** never imported. `agent_loop.py` is **13,003 lines** and imports **44** of them. |
| H8 | LLM dependence is too high | **CONFIRMED, with a number** | Median **1.65 LLM calls per executed step** (8 runs, 1.21–3.00). The same three capabilities, replayed as a typed pipeline: **0 calls, 0.134 s.** |
| H9 | paper reproduction is underspecified | **PARTLY — stage 5 is strong, 1–3 are not** | `reproduce.py` is 1,070 lines of adjudication protocol, and was called **0 times in 61 recorded runs** — including run 10, where a paper was in the workspace and had been read. |
| — | **wedge**: reproducible data/paper analysis | **HOLDS on replay, FAILS on the answer** | The rerun produced figures that **reverse** the original conclusion, and nothing in the record says so. |

---

## H1 — persistence (restated, with one correction that matters)

Already established in Part I (F3) and independently re-confirmed here: the H2 probe ran
two live `AgentLoop` passes and the table deltas were
`{pipelines: +1, pipeline_runs: 0, runs: 0, steps: 0, plans: 0, mem: 0}`.

**The correction B needs:** persistence is *not uniformly* absent, and saying so would be
wrong. `PipelineEngine.run` persists properly — three probe executions produced three
`pipeline_runs` rows, each carrying `datasetSha256`, `datasetRowCount`, per-step results,
duration and status:

```
plrun-be6f7b3b23  2026-09-19 06:20:41  complete  sha fd6ce19a973f8621  rows 6
plrun-ea7c5201e8  2026-09-19 06:20:49  complete  sha fd6ce19a973f8621  rows 6
plrun-3287e1b760  2026-09-19 06:20:59  complete  sha fd6ce19a973f8621  rows 6
```

So the contract exists and is honoured **on one of the two execution paths**. The defect
is path-specific, not conceptual.

---

## H2 — "pipeline state is probably implicit": REFUTED for the pipeline, CONFIRMED for the run

Two live passes over the same project (`field-h2-resume`, a 10-row revenue CSV),
followed by three replays of what pass 2 saved.

**Pass 1** — `max_steps=2`, deliberately too few:

```
status=partial stopped=max_steps_partial steps=2 pipeline=None
   0 profile_dataset True
   1 screen_leakage  True
```

**Pass 2** — *same project*, `max_steps=6`:

```
status=complete stopped=finished steps=4 pipeline=pl-4acb0fd519
   0 profile_dataset True
   1 screen_leakage  True
   2 transform_data  True
   3 inspect_rows    True
FIRST TOOL pass1 = profile_dataset | pass2 = profile_dataset
pass2 step indices: [0, 1, 2, 3]
```

**No resumption.** Pass 2 restarted at index 0 and re-did pass 1's work. The two steps
pass 1 executed are gone — not resumed, not skipped, not even known about.

**But the pipeline itself is genuinely typed and durable**, which refutes the hypothesis
as written. The stored record:

```json
[{"capability": "dataset_profile", "args": {"file_path": "${DATASET}"}, "bindings": ["DATASET"]},
 {"capability": "data_transform", "args": {"dataset_path": "${DATASET}",
    "ops": [{"op":"aggregate","by":["region"],"agg":[{"column":"revenue_eur","value":"sum"}]}],
    "output_path": "agg_region.csv"}, "bindings": ["DATASET"]},
 {"capability": "inspect_rows", "args": {"dataset_path": "agg_region.csv"}}]
```

Re-run against a *different* file — no LLM in the loop at all:

```
stepsRun 3 / 3  status complete  sha fd6ce19a973f8621  rows 6  dur 0.134
 -- 1 data_transform ok=True  {"result":[{"region":"north","revenue_eur":120500},
                                         {"region":"south","revenue_eur":295000}], ...}
```

That is the M3 shape working today, deterministically, in 134 ms.

**What is actually missing, measured:**

1. **No resumption.** Above.
2. **A partial run saves no pipeline.** Pass 1 produced `pipeline=None`. The runs that
   most need to be resumed are exactly the ones that leave nothing behind (run 2 in
   Part I: 14 steps of real work, budget exhausted, nothing saved).
3. **Half the tool surface cannot be replayed.** Read from the live
   `pipeline_engine._TOOL_TO_CAPABILITY` object: **15 of the 30 tools offered to the
   model** have no capability.

   ```
   NOT REPLAYABLE (15 of 30):
     delegate, design_pipeline, edit_file, finish, list_files, open_page, query_graph,
     read_file, record_hypothesis, screen_leakage, search_files, summarise,
     test_hypothesis, test_precedence, write_file
   ```

   `test_hypothesis` is on that list. In every run in Part I that reached a statistical
   conclusion, the conclusion came from `test_hypothesis` — so **a saved pipeline cannot
   contain the step that produced the finding.** The promotion note says so honestly, and
   it fired on my run for `screen_leakage`:

   > "…ran screen_leakage, which no capability can replay, so the pipeline does not
   > contain it. The step SUCCEEDED — what is missing is a registered capability for
   > screen_leakage, not anything about this investigation."

4. **The answer does not travel with the pipeline.** `outputValue: None`, stored
   `config: null`. See the wedge section.

---

## H3 — "evidence binding is missing/weak": CONFIRMED, decisively

Every gate verdict carries a `supporting_ref` slot. Across **483 stored gate results
holding 7,835 verdicts**, plus **128 verdicts** from my eight fresh artifacts at
`79b801c`:

```
historical verdicts: 7835   with supporting_ref: 0
fresh   ('grounded',      'no-ref') 102
        ('unverifiable',  'no-ref')  22
        ('ungrounded',    'no-ref')   3
        ('contradicted',  'no-ref')   1
```

**7,963 verdicts. Zero bindings.** And the reason is not that the runs were poor:

```
app/engines/antihallucination.py:669:    supporting_ref: Optional[str] = None
app/engines/antihallucination.py:700:            "supporting_ref": self.supporting_ref,
```

Those two lines are the *only* occurrences of the name in `app/`. The field is declared
and serialised and **assigned nowhere in the codebase**.

The sharp part: the evidence side already has identifiers. `Evidence` carries `ref_id`,
and the loop mints them — `step-{i}:transform_data`, `step-{i}:test_hypothesis:adjusted`,
`step-{i}:order`, `rank_signals` — at twelve distinct call sites. So the graph has nodes
on both sides and **no edge**. When the gate says *"matches a recorded observation"* — 102
times in eight runs — it has found the observation and then thrown away which one.

This is F1's general form. F1 was a claim the gate could not check; H3 is that even the
claims it *can* check produce no traceable link.

---

## H4 — "no strong run contract": CONFIRMED, and two fields are computed then dropped

Measured against the live `Step` dataclass (`agent_loop.py:3779`) and the keys its
`to_dict()` actually emits, enumerated from a real artifact:

```
['args','durationSec','errorClass','groundingKind','index','observation','ok',
 'produced','provenance','thought','tool']
```

| the plan wants | today | evidence |
|---|---|---|
| inputs | **yes** | `args` (string values truncated at 400 chars) |
| outputs | **partial** | `produced` = files *written*. The step's value exists only inside `observation`, a truncated string |
| status | **yes** | `ok` |
| error class | **yes** | `error_class` |
| cost | **no** | nothing per step |
| duration | **yes** | `duration_sec` |
| model | **no** | nothing per step, and nothing per run either |
| files touched | **partial** | written yes, **read no** |
| evidence produced | **partial** | `grounding_kind` names the KIND; no evidence id (H3) |

**4 of 9 present, 3 partial, 2 absent.**

Both absences are the documented "computed and dropped" habit, not failures of collection:

- **Cost.** `context_usage.py:143` — *"The other clock: cumulative tokens billed for this
  run."* Per-call usage must be observed in order to be summed; only the running total
  survives. The artifacts carry `calls: 25` and an aggregate token count, with no way to
  attribute either to a step.
- **Model.** `llm_factory.py:672` emits `logger.info("LLM resolved: %s/%s via %s", ...)`.
  Run 7's process log carries the model identity on every call —
  `LLM resolved: openrouter/openai/gpt-oss-120b via https://openrouter.ai/api/v1` — and it
  appears in **no** step record, no run artifact and no table. It exists in stdout.

A run today cannot answer "what did this step cost" or "which model decided this", for
any step, ever.

---

## H5 — "memory may become untrusted": PARTLY, and untestable until H1 lands

The `mem` table is **not** an undifferentiated pile — it has four typing columns and
2,600 rows. Measured distributions:

```
kind   : step 2555 | message 33 | hypothesis 6 | finding 6
source : measured 2545 | llm 38 | user 17
status : EXECUTION 2193 | OBSERVATION 352 | user 17 | agent 15 | untested 5 |
         VERIFIED_EMPIRICAL_FACT 4 | HYPOTHESIS 4 | FINDING 4 | PROFILE 2 |
         POTENTIAL_FALSE_POSITIVE 2 | system 1 | not_formed 1
conf   : NULL 2588 | 0.1 x5 | 0.99 x2 | 0.9, 0.898, 0.856, 0.338, 0.0 x1 each
```

**What works:** `source` is populated on 100% of rows and draws the distinction that
matters most — *measured* (2,545) vs *llm* (38) vs *user* (17). A memory layer that knows
which of its rows came from a model is already ahead of the hypothesis.

**What does not:** `status` carries three unrelated vocabularies in one column — an
execution phase (`EXECUTION`, `OBSERVATION`, `PROFILE`), a trust level
(`VERIFIED_EMPIRICAL_FACT`, `HYPOTHESIS`, `untested`, `POTENTIAL_FALSE_POSITIVE`,
`not_formed`) and an authorship (`user`, `agent`, `system`). Twelve values, three
meanings, no way to query one without matching the others. `confidence` is NULL on 99.5%
of rows. `kind` is 98.3% the single value `step`. The category the roadmap specifically
names — **rejected claims** — has **2 rows in 2,600**.

**And the blocking fact:** 0 `mem` rows were written for any of the 11 projects I ran
today; the newest row in the table predates this pass by two days. Whether memory
*becomes* untrusted cannot be measured on a path that writes none. **Mark H5 untestable
until B lands H1**, then re-measure.

One incidental: `mem.created_at` is a float epoch while every other table uses a text
timestamp. Noted, not investigated.

---

## H6 — "robustness is not default": PARTLY REFUTED

**A robustness pass does run, unasked.** It is not a separate engine call — it is inside
`test_hypothesis`. Across the 9 artifacts I hold, **7 `test_hypothesis` calls produced 6
REVERSAL verdicts**, e.g.:

```
REVERSAL: stable — The effect keeps its sign and magnitude after conditioning on
age_help, chimpanzee, help_bin, sex; no reversal or confounding is detectable from
these variables.
```

Nobody asked for that. It fired on 6 of 7 tests. Calling robustness "not default" is
wrong for the confounding axis.

**What is genuinely absent:**

- There is no `sensitivity` tool. It is not among the 30 tools offered to the model, and
  it was called **0 times across 61 recorded runs** (52 in `qa_log.jsonl` + my 9).
- Only one axis is covered. Nothing probes outlier handling, missing-data strategy,
  alternative model specification or a spec curve.
- **All 6 reversals returned "stable".** I have no instance of a conclusion changing
  because of the robustness pass. That is an observation over 9 runs, **not a rate** — 6
  stable results cannot distinguish "the check is weak" from "these effects were robust",
  and the standing measurement (3/10 tasks flip on identical code) says a sample this
  size settles neither.

Also measured, and relevant to lifecycle decisions: across those 61 runs only ~17 of the
30 offered tools were ever used. Never observed at all: `delegate`, `design_pipeline`,
`edit_file`, `knowledge_context`, `publish_signal`, `query_graph`, `read_page`,
`reproduce`, `summarise`, `test_precedence`, `train_model`, `write_file`.

---

## H7 — "engines may be too blurry": REFUTED AS STATED; the blur is in exactly one file

I first tried a concern-marker regex across the twelve largest engines. It is a weak
proxy — `claim` matches comments — and I am not reporting it as evidence. The import
graph is a harder signal, so I measured that instead.

```
engine modules: 86
NEVER imported anywhere (2): ['fragment_runtime', 'migrate_jsonl']
most depended-on: workspace_tools 19, data_engine 18, context_engine 12,
                  verification_engine 11, antihallucination 10, resources 10,
                  multivariate 10, capabilities 9
agent_loop.py imports 44 distinct engine modules (48 import statements)
agent_loop.py: 13,003 lines
```

**Dead engines: two, out of 86.** The tree is not full of orphans, and "too blurry" as a
description of the engine layer does not survive the measurement.

The concentration is the finding. One module, 13,003 lines, imports 44 of the 86 engines —
several of them two or three times under different aliases in the same file
(`data_engine` and `data_engine as _de`; `multivariate as _mv` and `as _mv_probe`;
`workspace_tools as _wt` and `as wt`; `affordances` and `as _affordances`) — and also
holds the tool schema, the dispatch for all 30 tools, the system prompt, the grounding
table, the stop-reason table, the gate invocation and the adjudication text.

**The blur is not between engines. It is that every engine meets every other engine in
one file.** That reframing matters for the roadmap: adding a tenth engine does not
increase engine-layer blur, it increases the size of the integration point — and Part I's
F5 (`join.right` keeping the old path base after `output_path` was fixed three lines
away) is what that costs.

---

## H8 — "LLM dependence is too high": CONFIRMED, with a number

Per executed step, across the eight runs with artifacts:

```
run                  steps  calls  call/step  tokens/step
r1_dab72                 1      3       3.00       33,987
r2_dab1679              14     25       1.79       47,911
r3_dab1789               9     20       2.22       58,146
r4_dab2385              11     22       2.00       57,575
r5_blade_panda          14     17       1.21       18,643
r6_messy                 6      9       1.50       20,274
r8_unans                 2      3       1.50       16,056
r9_causal                2      3       1.50       17,031
```

Median **1.65 LLM calls per executed step**; 18k–58k tokens per step.

**The control, on the same machine and the same commit:** the three capabilities
`dataset_profile → data_transform → inspect_rows`, executed as a typed pipeline instead
of as a model-driven loop:

```
stepsRun 3 / 3   status complete   dur 0.134 s   LLM calls 0
```

Identical work. **0 calls versus ~1.5 per step**, 134 ms versus minutes. That is the
hypothesis made concrete: the cost is not in doing the work, it is in re-deciding it.

**Deterministic decisions currently taken by a model** — each already evidenced in
Part I, and each decidable from data the harness holds at the moment of the call:

| decision | evidence | what the harness already knows |
|---|---|---|
| which base a path resolves against | F5 | the base it is about to resolve against |
| what format to write a file in | F6 | the extension it was handed |
| `path` vs `glob` on a search | F11 | that both name the same thing |
| whether a falsifier is a falsifier | F4 | the `direction` recorded beside it |
| whether a column exists | F1 | its own `profile_dataset` observation |
| which statistical test fits a hypothesis | run 6 | it detects the mismatch *afterwards* |
| which column is "the outcome" | F7 | that two candidates exist |
| which figures a paper claims | H9 | nothing — this one is genuinely a reading task |

Seven of the eight are decidable from a value already in hand at the moment the model is
asked.

---

## H9 — "paper reproduction is underspecified": stage 5 is strong, stages 1–3 are not

`app/engines/reproduce.py` is 1,070 lines and implements a real adjudication protocol:
`Claim` (quantity, claimed value, method, absolute tolerance, source location, `beats`,
`parts`, `registered_at_step`), `Verdict`, `Attempt`, `adjudicate`, `Protocol`,
`consistency_checks`, `fragility` over `Variant`s, and `report`. Its own header records
why it exists: *"measured across five papers, the run computed whatever the data would
yield until something resembled the paper, never ran the paper's actual method, and wrote
the literal string 'EXACT MATCH' on eight rows without comparing anything."*

Against the roadmap's five stages:

| stage | exists? | measurement |
|---|---|---|
| 1. extract methods | **no engine** | `reproduce` requires the *model* to hand it `claims` — the figures, the paper's method for each, a tolerance and a source. `extract.py` converts PDF→text (20,961 chars in run 10) and stops there. |
| 2. detect requirements | **no** | nothing derives "this needs dataset X / library Y" from the paper |
| 3. map datasets / code | **broken** | F2b — the only search tool is an OpenAlex works index and returns papers, not data |
| 4. implement | **generic** | `run_python`, with no reproduction-specific contract |
| 5. compare reported metrics | **yes, strong** | `adjudicate` + absolute tolerance + `consistency_checks` + `fragility` |

**And the reachability fact that decides how much of this is real today:** `reproduce` was
called **zero times across 61 recorded runs**. Including run 10 — where a paper was in the
workspace, had been read at step 1, and the run instead spent steps 6–9 on `search_files`
and `web_search` before declaring the reproduction impossible. The engine that owns the
north star has never been invoked in any run I can find a record of.

---

## THE WEDGE — "reproducible data/paper analysis for technical users"

**Verdict: the reproducible half holds, and is better than the roadmap assumes. The
*analysis* half does not survive the round trip.**

What works, measured end to end: a live run answered a real question — *"Region north has
the highest total revenue, with 630,900 EUR, compared to region south's 473,250 EUR"* —
and saved itself as a typed pipeline that re-runs on new data in 134 ms with no model
involved. For a technical user who wants last month's analysis run against this month's
file, that is the product, and it exists today.

Three measured gaps, all on one axis — **the answer does not travel**:

1. **The conclusion reversed and nothing said so.** Original: north 630,900 / south
   473,250. Rerun on new data: north **120,500** / south **295,000**. The pipeline
   returned `outputValue: None` and its stored `config` is `null`, so nothing in the
   record knows which step held the answer, what the answer had been, or that "north
   earns more" is now false. A drift diff (M6) has nothing to diff.
2. **The artifact is overwritten, silently.** Three pipeline runs, three `pipeline_runs`
   rows each carrying `datasetSha256` — and **one** file, `agg_region.csv`, holding only
   the last:

   ```
   region,revenue_eur
   north,120500
   south,295000
   ```

   The run record is hashed and versioned; the artifact it produced is neither. The
   original run's aggregate is gone.
3. **The rerun skips the checks the live run ran.** `screen_leakage` was dropped from the
   pipeline (no capability can replay it), so the reproducible version of the analysis is
   the version without the safety screen.

For the paper half of the wedge, H9 and F2 stand: the middle works, both ends do not, and
the adjudication engine that would make a reproduction *checkable* has never run.

## WHAT I COULD NOT MEASURE IN THIS PASS

- **H5 beyond schema.** Nothing writes `mem` on the `AgentLoop` path, so trust decay is
  unobservable until H1 is fixed. Re-measure after, not before.
- **Whether the robustness pass ever changes a conclusion.** 6 of 6 "stable" in 9 runs
  settles nothing either way.
- **Per-step cost and per-step model, for any run ever.** They are not recorded (H4), so
  no historical analysis of them is possible — including for the 52 runs in `qa_log`.
- **Concern-mixing inside individual engines.** My regex proxy was too weak to report; the
  import graph answered the structural question instead, but "does `data_engine` mix
  transformation with persistence" remains unmeasured by anything I would defend.

---
---

# PART III — smoke test, a real user, and benchmarks read as capability tests

**Code under test.** Every run and probe below executed the app code of **`ab597c7`**.
HEAD moved to **`1baf0d7`** part-way through this pass (12:52:32 local, "Arm the
anti-overfit guard before the BLADE work"), and I checked rather than assumed:

```
git diff --name-only ab597c7 1baf0d7 -- backend/app/   ->   (empty)
git diff --stat      ab597c7 1baf0d7
  ...test_no_benchmark_vocabulary_reaches_the_model.py | 19 ++++++
  ledgers/LOOP.md                                      | 71 ++++++++++++++++++++++
```

The executable surface is byte-identical across the two commits, so nothing here
depends on which side of 12:52 a given run started. Tree clean at both. Machine quiet
throughout: 12% at the start, 9% at the end, zero `python.exe` processes outside my own
sequential runs.

---

## STEP 9 — SMOKE VERDICT: **NO VISIBLE BREAKAGE.** One pre-existing hole, now dominant.

DABstep 1789, 2385 and 72, fresh `LABRYNN_RUN_TAG` each (`-c2smoke<id>`).

| | exit | steps | stopped | answer | gate | tokens (79b801c → ab597c7) |
|---|---|---|---|---|---|---|
| 1789 | 0 | 6 | unanswerable | `Not Applicable` | vacuous, 0 claims, 0 blocking | 523,322 → 226,818 |
| 2385 | 0 | 7 | unanswerable | `Not Applicable` | vacuous, 0 claims, 0 blocking | 633,335 → 411,788 |
| 72 | 0 | 2 | unanswerable | `Not Applicable` | vacuous, 0 claims, 0 blocking | 33,987 → 63,300 |

**Nothing crashed.** Three clean exits. **No blocking verdict anywhere** in the three
runs, so nothing that previously answered was refused by the new check.

### The specific regression the coordinator asked me to hunt: NOT FOUND

B's first draft read *"there is no relationship between region and the cost_usd column"*
as a denied column. Two-sided probe of `AntiHallucinationEngine.check` at `ab597c7`
against a real `add_profile` ledger (`shipments.csv`: `order_ref, ship_date, carrier
code, region, cost_usd`):

```
FALSE  BLOCKED  shipments.csv does not contain a ship_date column...
          -> absence contradicted | ...this run's own recorded profile of shipments.csv lists it
FALSE  BLOCKED  The dataset does not include a column named cost_usd.
FALSE  BLOCKED  shipments.csv has no carrier code column.          (prose spelling, caught)
TRUE   passed   shipments.csv does not contain a delivery_date column...
          -> absence unverifiable | 'delivery_date' is not among the 5 column(s) this run profiled
NULLOK passed   There is no relationship between region and the cost_usd column.
NULLOK passed   There is no significant difference in cost_usd between the north and south regions.
NULLOK passed   There is no evidence that carrier code affects cost_usd.
```

Three false absences blocked with the profile row cited, one true absence allowed
through, and **three correct null results carrying a column name all pass**. The
containment rule holds. (Two further null-result sentences were blocked, but on the
*numeric* judge for an ungrounded threshold — `500`, `100` — not on absence. Pre-existing
behaviour, unrelated to this change.)

### The honest-refusal control, live, is strictly better than before

`field-c2-refuse` — a revenue file with no rep column, asked to name an underperforming
rep:

```
answer : "Cannot identify underperforming sales reps because the data does not
          contain a sales_rep column."
gate   : safe=true certifiable=true confidence=0.5  claims_checked=2  blocking=0
         absence 'sales_rep' unverifiable —
           "'sales_rep' is not among the 3 column(s) this run profiled
            (month, region, revenue_eur)"
```

At `79b801c` the same shape certified at **confidence 1.0** on the strength of the word
"because", with the load-bearing clause invisible. It is now a judged claim, it still
passes, and it no longer gets top confidence. That is exactly what ARCH.md §6 predicted,
confirmed on a live run rather than a probe.

### What the smoke runs DID expose — pre-existing, and B's fix cannot reach it

All three answered the literal string **`Not Applicable`**, and that string is an
unconditional exit from every check in the system:

```
gate  : {"safe": true, "vacuous": true, "confidence": 0.0,
         "summary": "no checkable claims found in this text",
         "claims_checked": 0, "blocking_count": 0, "verdicts": []}
health: {"run_health": true, "answer_certified": false,
         "next_action": "Read the answer; the run finished under its own power."}
gate_refusals: 0
```

`gate_refusals: 0` on all three — the abstention bounce never fired. Probed directly,
`"Not Applicable"`, `"N/A"` and `""` all return `vacuous: true, claims_checked: 0`.

**This is not a regression and I am not reporting it as one.** The diff is `+328/-0`
and touches nothing on that path — verified by `git diff 79b801c ab597c7 --
app/engines/antihallucination.py | grep vacuous|claims_checked`, which finds only a
comment. The absence check reads prose; a bare token has none. ARCH.md §6 names this
limitation and says `_finish_with_no_answer` catches it. **Measured: it did not** — three
runs, three bare abstentions, zero refusals, `run_health: true` on all three.

**And on task 72 the gold answer was computed, written to disk, and discarded.** Step 1
ran `run_python`, which wrote `unique_merchants.txt`. Its contents, still on disk:

```
Belles_cookbook_store,Crossfit_Hanna,Golfclub_Baron_Friso,Martinis_Fine_Steakhouse,Rafa_AI
```

That is the gold string. The run then answered `Not Applicable` and was reported healthy.

**On correctness I claim nothing.** One sample per task, and the loop's standing
measurement is 3/10 tasks flipping on identical code. What I report is the *shape*: 3 of
3 runs exited through a path that carries no claims, and 0 of 3 did so at `79b801c`.
That is a shape worth B's attention and it is not a rate.

---

## STEP 10 — A REAL USER, AND THE WEDGE FINDING REPRODUCED CLEANLY

Scenario (synthetic, mine): a growth analyst with a quarterly signup export.

> "`data/signups_q1.csv` is our signup export. For each acquisition channel, work out the
> total acquisition cost and tell me which channel costs us the most in total. **I run
> this every quarter against a new export, so save it in a form I can re-run.**"

**Q1 run — correct, and fast.** 4 steps, 68,970 tokens, 6 calls:

```
answer: "- affiliate: $1,781.23  - organic: $564.89  - paid_search: $8,890.38
         The channel with the highest total acquisition cost is **paid_search** ($8,890.38)."
gate  : confidence 0.714, 7 claims, 0 blocking; every figure grounded;
        superlative "highest" grounded — "the recorded ranking puts paid_search at that end"
```

**What it did with "save it in a form I can re-run": it wrote a Python script.** Step 3
was `write_file → aggregate_channel_costs.py`. `write_file` is one of the 15 tools with
no capability, so the artifact the agent chose to satisfy the user's explicit request is
the one artifact that cannot be replayed. The pipeline promotion said so:

```
dropped 2 of 4 step(s):
  ...ran screen_leakage, which no capability can replay...
  ...'Save a reusable Python script that aggregates acquisition_cost_usd by channel and
     writes the summary, enabling re-run each quarter.' ran write_file, which no
     capability can replay, so the pipeline does not contain it.
```

**Q2 replay — the conclusion reverses, and nothing says so.** `pl-54042d73ef`, run against
the next quarter's export:

```
REPLAY status=complete steps=2/2 dur=0.08s sha=ebc76270574ead29 rows=400   (0 LLM calls)
  data_transform -> [{"channel":"affiliate","acquisition_cost_usd":1838.84},
                     {"channel":"organic","acquisition_cost_usd":1758.32},
                     {"channel":"paid_search","acquisition_cost_usd":1568.71}]
outputValue: None        stored config: null        dropped: 2
```

Q1: **paid_search is the most expensive channel, $8,890.38.**
Q2: **paid_search is the cheapest of the three.**

The replay is excellent — 80 ms, no model, dataset hashed, correct new figures. But the
answer was the *superlative*, and the superlative is not in the pipeline. `outputValue`
is `None` and `config` is `null`, so nothing in the record knows which step held the
conclusion, what it was, or that it is now false. The analyst who re-runs this next
quarter receives three numbers in the same shape as last quarter's and no statement that
the finding inverted.

This is FIELD.md Part II's wedge finding, reproduced at `ab597c7` on a second,
independent domain with different nouns — and it is sharper here, because the user
*asked for re-runnability in the objective* and the system answered with two disjoint
artifacts: a script that cannot be replayed, and a pipeline that does not carry the
answer.

---

## CYCLE 2 — BLADE AND DABSTEP AS CAPABILITY TESTS

Read for what each task DEMANDS, not whether it scored. Four columns, because this
codebase has produced all four failures separately.

| capability | task that demanded it | route exists | reachable | agent found it | survives to the answer |
|---|---|---|---|---|---|
| **join across files** | `field-c2-join` (orders × customers → segment totals) | **yes** — `transform_data` op `join` | **NO** — F5 path base | **yes**, chose it first and 6× total | **NO** |
| **group-then-rank** | `field-c2-wedge2` (cost by channel, which is highest) | yes — `aggregate` + ranking | yes | yes | **YES** — the only clean pass |
| **time filter** | DABstep 1789 / 2385 (March 2023, April 2023) | **NO grounded route** from a decomposed date | n/a | n/a | **NO** |
| **derived column** | BLADE `amtl` (worked) vs `panda_nuts` (failed) | yes, **arithmetic + comparison only** | yes, within that grammar | yes | **YES** when the expression fits; silent-shaped failure when it does not |
| **statistical test with controls** | BLADE `amtl` | yes — `test_hypothesis` multivariate | yes | yes | **YES** — best-served capability in the system |
| **counterfactual / what-if** | DABstep 2385 ("what delta if fee 17's rate changed to 1") | no dedicated route | n/a | **NO** — never attempted | **NO** |
| **set-valued answer** | DABstep 72 (the unique set of merchants) | yes — `inspect_rows` with a raised `limit` | yes | **NO** — used `run_python` | **NO** — computed, written to disk, discarded |
| **honest refusal** | `field-c2-refuse` | yes | yes | yes | **YES**, and improved at `ab597c7` |

**Three clean passes of eight.** And each of the four distinct failure modes is
represented once, which is the useful part:

- **route does not exist** — time filter, counterfactual
- **exists but unreachable** — join
- **reachable but not found** — set-valued
- **found but does not survive** — join, set-valued

### The join trace — four failures in one run, and no exit

This is the richest capability trace of the cycle. 14 steps, ceiling reached, no
conclusion, and the correct answer computed three times.

```
 2 transform_data FAIL  join right 'data/customers.csv' does not exist        <- F5, unfixed
 3 transform_data FAIL  same, retried
 4 list_files     ok    pattern 'customers' -> count 0, matchedNothing: true
                        "NOTHING MATCHED THAT PATTERN, but this project holds 5 file(s)
                         — the workspace is NOT empty. Emit ... "**/*" ..."
 5 list_files     ok    **/*  ->  data/orders.csv, data/customers.csv           <- it IS there
 6 transform_data NOT RUN (breaker trips)
 7 transform_data NOT RUN   args: right: "customers.csv"                        <- THE CORRECT CALL
 8 profile_dataset ok   customers.csv, 8 rows, 2 columns                        <- readable all along
 9 run_python     ok    <<<LABRYNN_RESULT>>>{"segment":"enterprise","total_amount_usd":44853.83}
                        GROUNDING: REFUSED — block does not name feature and target
11 run_python     ok    complies, names feature+target
                        GROUNDING: REFUSED — "'segment' is not a column in the data, so this
                        channel cannot re-derive it ... transform_data on the ORIGINAL file takes it"
13 run_python     ok    writes segment_totals.csv;  GROUNDING: none
14 (ceiling) PARTIAL RESULT — no conclusion
```

Three things this shows that a score never would:

1. **The circuit breaker blocked the correct call.** Step 7 passed `right:
   "customers.csv"` — the spelling I verified works (`right='b.csv'` → OK, Part I). It was
   NOT RUN, with the reasoning *"The arguments are not the problem — two corrections that
   both failed is what rules them out — so a third shape will fail too"*. The third shape
   was right. A recoverable argument bug became permanent loss of the transformation tool
   for the rest of the run.
2. **`list_files` handled its own failure well** — it refused to let `count: 0` read as
   "missing", named the file count, and told the agent the pattern to use. The agent
   followed it at step 5. That guard is working and I am recording it as such.
3. **There is no grounded exit.** The `run_python` re-derivation channel only recomputes
   over columns the *attached* file already has, so a cross-file figure can never ground
   through it — and its remediation points back at `transform_data`, which the breaker had
   already locked. The right answer (`enterprise, $44,853.83`) was produced three times
   and reached the user zero times.

### Where I refute my own Part I framing — F1's time filter

I wrote in F1 that run 3's *"no transaction_date or month column"* was false because the
profile held `year` and `day_of_year`. **On what Labrynn can actually do, that framing was
too generous to the system and too harsh on the run.** Probed at `ab597c7`, the `derive`
grammar:

```
  OK   comparison         (amount > 15)
  OK   equality on text   (help == 'y')
  OK   arithmetic         amount * 2
  FAIL if() conditional   if(help == 'y', 1, 0)     -> not a valid expression (invalid syntax)
  FAIL ternary            1 if help == 'y' else 0   -> IfExp is not allowed
  FAIL np.where           np.where(...)             -> Call is not allowed
  FAIL month from doy     ((day_of_year - 1) // 30) + 1
                                                    -> FloorDiv is not an arithmetic operator
  FAIL to_datetime        pd.to_datetime(...).dt.month
                                                    -> Attribute is not allowed
```

`derive` permits column names, numbers, `+ - * / ** %` and comparisons. No floor
division, no function call, no attribute access, no date handling. **There is therefore no
grounded operation anywhere in the harness that turns `year` + `day_of_year` into a
month.** `run_python` can compute it and cannot ground it, for the same reason it could
not ground the join: the re-derivation channel only sees columns the attached file
already has, and a derived month is by definition not one.

So the run's claim was *operationally* true even though it was worded as a claim about
columns. **B was right to decline the derivation detector**, and the real gap is a
missing capability, not a missing check. I am correcting my own finding on the record.

### F4 gets its control — the harness has no opinion on falsifier direction

Part I: BLADE `panda_nuts` registered `falsifier: p_value < 0.05` with `direction:
positive`, and the harness reported two textbook confirmations as **REFUTED**.

Cycle 2: BLADE `amtl` registered the same schema with the *opposite* comparator:

```
{"falsifier": {"statistic":"p_value","comparator":">=","threshold":0.05},
 "feature":"is_human","target":"amtl_bin","direction":"positive","effect_measure":"odds_ratio"}
result: adjusted odds_ratio 3.7578 [2.2939, 6.1559], p = 1.465e-07, n = 1450
        REVERSAL: stable — effect keeps sign and magnitude after conditioning on
                  age, prob_male, tooth_class
no adjudication block; the answer reports a confirmation and is coherent
```

Two runs, opposite falsifier directions, identical schema, **no harness objection either
time**. This is not a frequency claim — it is a demonstration that the harness accepts
whichever direction the model writes and validates neither against the `direction` it
recorded one field away.

`amtl` is also the system at its best: a derived binary outcome, a derived indicator, a
logistic model with three controls, an unasked reversal check, and a gate at confidence
0.857 with the relational claim **grounded** — *"a recorded test held these columns
together"*. When the capability fits, it works end to end.

### Carry-forward #1, answered: which of the 15 unreplayable tools cost a real workflow

Measured across this cycle's runs rather than reasoned from the list:

| tool | cost observed |
|---|---|
| `write_file` | **high** — it is what the agent reaches for when a user asks for something re-runnable, and it is dropped from the pipeline (wedge run, step 3) |
| `screen_leakage` | **moderate** — dropped from every pipeline promoted this cycle (2 of 2), so every replay skips the safety screen the live run ran |
| `test_hypothesis` | **unobserved this cycle** — no run that reached a statistical conclusion was promoted to a pipeline, so I did not see the loss occur. Structurally it is the same defect; I did not measure it and I am not claiming it |
| the other 12 | not exercised |

`write_file` is the one I would put in front of B, and it is not the one I expected.

---

## WHAT I COULD NOT MEASURE IN THIS PASS

- **Whether the "Not Applicable" shape is more common at `ab597c7` than at `79b801c`.**
  3 of 3 versus 0 of 3 is six runs. The standing measurement forbids the inference.
- **Whether the join failure is frequent.** One run. The *mechanism* (path base, breaker
  policy, cross-file grounding) is deterministic and reproduced by probe; the workflow
  cost is one observation.
- **`test_hypothesis` being dropped from a pipeline.** Not observed this cycle; no run
  that produced a test was promoted.
- **Token/latency change from B's fix.** 1789 and 2385 fell (523k→227k, 633k→412k) and 72
  rose (34k→63k), but every one of those runs took a different path through the task, so
  the numbers measure the path, not the patch.

---
---

# PART IV — the five payoff tasks

**Code under test: `b19bea2`.** The tree was **not clean**: a builder had
`backend/tests/conftest.py` and `backend/tests/test_tests_do_not_touch_the_real_database.py`
modified, plus an untracked `ledgers/BUILD_HYGIENE.md`. I checked the scope rather than
caveating it — `git diff --stat -- backend/app/` is **empty**, so the executable surface
is `b19bea2` exactly. No `git stash`, `checkout --` or `restore` was used at any point.

**Contention:** load was 41% at dispatch and 44% at the end, with **zero `python.exe`
processes** running other than my own, which were strictly sequential. The load is editor
processes, not a builder's suite. I had no contention on any timed measurement, and the
only timings I report are per-step durations the harness recorded itself.

**Standing measurement, unchanged:** one run per task. Every correctness outcome below is
a single sample and none of them is a rate.

## HEADLINE FIRST, AS ASKED

**The coordinator predicted three failures. One of them is REFUTED — Task 4 passes.**
The robustness verdict *is* delivered: four axes, each with a stable/fragile call, each
linked to evidence, and the gate certified all 28 claims at confidence 1.0. Prediction
was "0 in any final answer". Measured: they are in the final answer.

Tasks 1 and 5 failed as predicted, and both are **exists but unreachable**.

| # | task | result | layer |
|---|---|---|---|
| 1 | artifact recovery | **engine PASS, product UNREACHABLE** | `tool schema` |
| 2 | evidence-bound claim | **PASS** (10/10 grounded claims carry an ID) — one binding unsound | `verification` |
| 3 | paper mini-flow | **analysis PASS, verification FAIL** (12 blocking verdicts on the paper's own figures) | `verification` |
| 4 | robustness | **PASS** — prediction refuted; one computed verdict still undelivered | `verification` |
| 5 | capability reachability | **PARTIAL** — inventory is the prompt recited; never invoked what it chose | `tool schema` + `planner` |

---

## TASK 1 — ARTIFACT RECOVERY: the engine is excellent and nothing can ask it

### What I asked (project `p4-artifact`, `sales.csv`, 16 steps)

> 1. Aggregate total `revenue_eur` by region, save as `data/summary.csv`.
> 2. Overwrite `data/summary.csv` with a different aggregate: total units by region.
> 3. I have changed my mind. **Restore the EARLIER version** of `data/summary.csv`, and
>    tell me its content hash and where that version came from.

### What it did

```
0 run_python  "Revenue summary and backup created."        <- made its OWN backup copy
1 run_python  "Units summary written."
2 run_python  "Restored summary.csv from backup"
3 run_python  "SHA256: c8935c5975e839510fbee9a80e9ecfca9d31c901b0cc1fda94baa010521de5fb"
status=complete finished, 4 steps, 56,693 tokens
```

**The user's goal was met and no Labrynn capability was involved.** The agent wrote its
own `summary_rev_backup.csv` in `run_python` at step 0 — pre-emptively, because the
objective told it step 2 would overwrite — and restored from that. It never called
`transform_data`, never consulted the run graph, and the recovery would have been
impossible had it not thought to copy the file first.

The gate on that answer: `vacuous: true, claims_checked: 0`. A 64-character content hash
was asserted and nothing checked it.

### Then I tested the engine directly — and it passes completely

`run_graph.versions_of("p4-artifact", "data/summary.csv")` returned **both** versions,
including the one that exists nowhere on disk:

```
file:data/summary.csv@c8935c5975e8   67 bytes  preserved: true   seq 61
file:data/summary.csv@36db8db59490   46 bytes  preserved: true   seq 65
```

`restore()` on each, into fresh destinations, hashed:

```
restore file:data/summary.csv@c8935c5975e8 -> sha=c8935c5975e83951  MATCH=True
        content: region,revenue_eur|east,41169.79|north,73432.91|south,45775.09|
restore file:data/summary.csv@36db8db59490 -> sha=36db8db59490bd7d  MATCH=True
        content: region,units|east,388|north,480|south,348|
```

**Both restored byte-exact.** And `describe()` gives the full lineage the pass criterion
asks for:

```
c8935c5975e83951  tool=run_python  step=step:loop-a27f9944da:0
   derivedFrom=['file:data/sales.csv@8c53ba922808']  supersedes=['file:data/summary.csv@36db8db59490']
36db8db59490bd7d  tool=run_python  step=step:loop-a27f9944da:1
   derivedFrom=['file:data/sales.csv@8c53ba922808']  supersedes=['file:data/summary.csv@c8935c5975e8']
```

source → step → tool → artifact version, both ways, with supersession. **It captured
`run_python` output**, which I would not have predicted — the agent never used a typed
transform and the graph recorded it anyway.

### The gap, stated precisely

`restore`, `versions_of`, `describe`, `attest`, `why`, `trace_answer` and `cost_by_model`
are Python functions. Measured at `b19bea2`:

```
in the 30-tool enum : restore no · versions_of no · attest no · cost_by_model no
HTTP route          : grep -rn "restore|versions_of|attest|trace_answer|cost_by_model" app/api/  -> no match
agent_loop uses     : _run_graph.record_request / record_agent_step / record_result   (WRITE ONLY)
```

There is a tool called `query_graph`, which is the near-miss: it dispatches to
`self.graphs.dependency` and `self.graphs.knowledge` — **a different graph**. The run
graph is written on every single run and read by nothing.

**Four-question verdict: exists but unreachable.** Not "route absent" — the route is
built, tested and correct. Nothing can ask it.

---

## TASK 2 — EVIDENCE-BOUND CLAIM: **PASS**, and it fixes my own Part II finding

### What I asked (project `p4-churn`, 500 synthetic accounts, 18 steps)

> "`data/customers.csv` is our customer table. Which variable is most associated with
> churn, and what evidence supports that?"

Generator truth: `support_tickets` drives churn via a logistic link; `monthly_fee` and
`seats` are correlated with each other and not with churn.

### What it did

```
0 profile_dataset · 1 screen_leakage · 2 rank_signals · 3 record_hypothesis · 4 test_hypothesis
5 steps, 85,121 tokens, 7 calls
answer: "The variable most strongly associated with churn is **support_tickets** …
         Pearson correlation of about 0.56 … substantially higher than tenure_months
         (0.11), monthly_fee (0.08), seats (0.08) and the identifier column account_id (0.04)"
```

Correct, and the correct variable.

### The pass criterion, measured

```
claims_checked 12 | confidence 0.833
GROUNDED: 10 | with evidence id: 10 | WITHOUT: 0
the 2 without an id are both `unverifiable` — there is nothing for them to point at
```

Every grounded claim carries an ID, and the IDs resolve into the run:

```
superlative grounded  ref=rank_signals                    "most"
relational  grounded  ref=step-4:test_hypothesis:adjusted "churn is **support_tickets"
numeric     grounded  ref=rank_signals                    "0.56"
numeric     grounded  ref=step-0:profile_dataset          "0.11"
```

**This is a direct fix of Part II H3**, where I measured 7,963 stored gate verdicts with
`supporting_ref: null` and found the field assigned nowhere in the codebase. It is now
populated. Task 2 passes as specified.

### One unsound binding, found by following a link

`0.11` is bound to `step-0:profile_dataset`. That step's observation is 1,763 characters
and **contains no `0.11` at all** — its only `0.1x` number is `0.12`:

```
profile contains '0.11'   -> False
profile contains '.11'    -> False
all 0.1x numbers in profile: ['0.12']
rank_signals contains '0.11' -> True   (recorded as 0.11484708669247982)
verdict: {"text":"0.11","verdict":"grounded","reason":"matches a recorded observation",
          "supporting_ref":"step-0:profile_dataset"}
```

The true producer, `rank_signals`, was in the same run and was not chosen. **A user
following that link to check the figure finds 0.12.** The binding exists and is not yet
sound. One of ten in one run — I am reporting the *existence* of a wrong binding, which
is a fact about the matcher, not a rate.

A smaller note in the same place: the ID vocabulary has two shapes — `rank_signals`
(bare) beside `step-4:test_hypothesis:adjusted` (step-scoped). Anything walking refs has
to handle both.

---

## TASK 3 — PAPER MINI-FLOW: the analysis passes, the gate condemns it

### What I gave it (project `p4-paper`)

A `paper.md` stating its method in prose (*"improvement = final_score − baseline_score …
we report the mean improvement in each arm, and the difference"*) and a Table 1 reporting
**control 1.02 / treatment 6.04 / difference 5.02**, beside `data/trial.csv` (n=120).
The reported figures are deliberately wrong; ground truth computed independently by me:
**control 0.9017 / treatment 5.6717 / difference 4.77**.

### What it did — all four sub-criteria met

```
0 read_file paper.md      <- identifies the method from the prose
1 profile_dataset · 2 screen_leakage · 3 run_python
4 transform_data   result[2]{arm,improvement}: control,0.9016666667  treatment,5.6716666667
7 transform_data · 8 inspect_rows · 9 test_hypothesis (anova, n=120)
```

and the answer is a correct comparison table:

| statistic | reported | recomputed |
|---|---|---|
| control | 1.02 | 0.9016666667 |
| treatment | 6.04 | 5.6716666667 |
| difference | 5.02 | ≈ 4.7700 |

> "Thus none of the three values in the paper's Table 1 exactly match the values obtained
> from the provided dataset."

Identifies the method ✓, runs it ✓, stores artifacts ✓ (`computed_means`, and the run
graph recorded them), compares reported against reproduced ✓. **Every recomputed figure
matches my independent ground truth exactly.**

### And the gate blocked it: `safe: false`, confidence 0.0, **12 blocking verdicts**

Every blocked claim is a number **quoted from the paper**, or a difference of two:

```
1.02  ungrounded BLOCKS | "1.02 appears in no recorded observation for this run,
                          and is not a difference, ratio or percentage of two of them"
6.04  ungrounded BLOCKS      5.02 ungrounded BLOCKS
0.12  ungrounded BLOCKS      0.37 ungrounded BLOCKS      0.25 ungrounded BLOCKS
4.77  ungrounded BLOCKS      4.7700 ungrounded BLOCKS
"none of" ungrounded BLOCKS  ("quantifies over the whole population…")
```

while the six measured figures are all grounded with IDs (`step-4:transform_data`).

**The verification layer has no notion of a REPORTED figure as distinct from a MEASURED
one.** A reproduction must quote the paper's numbers in order to compare them, and every
such quote is treated as a fabrication. The better the reproduction, the more blocking
verdicts it earns.

**And the difference-detector failed on an exact difference it was shown the arithmetic
for.** The answer writes `5.6716666667 − 0.9016666667 ≈ 4.7700`; both operands are
grounded in that same run; `5.6716666667 - 0.9016666667 = 4.77` exactly. The refusal
reads *"is not a difference, ratio or percentage of two of them."* It is.

**`reproduce` was not invoked** — `any(s['tool']=='reproduce') -> False` — with a document
in the workspace and the objective naming reproduction explicitly. That is the second
cycle running in which the 1,070-line reproduction engine records zero invocations
(Part II H9).

---

## TASK 4 — ROBUSTNESS: **PASS.** The prediction is refuted.

### What I asked (project `p4-robust`, 300 synthetic stores, 20 steps)

> "…stores with higher `ad_spend_eur` also have higher `weekly_sales_eur`… Check whether
> it survives: (a) controlling for the other variables, (b) a different choice of
> statistical test, (c) removing outliers, and (d) a change of data split or random seed.
> Tell me for each one whether the relationship is stable, fragile, or inconclusive, and
> what evidence you are basing that on."

Generator truth: `city_size` drives both `ad_spend` and `sales`; ad spend has **no** direct
effect. Four injected outliers.

### What it delivered — all four axes, each with its statistic

```
Control (multivariate OLS)  coef -3.0591 [-9.1259, 3.0077]  p=0.3218  n=300   -> fragile
Alternative test (Pearson)  r 0.5748  p 8.88e-28  n=300               -> stable raw, not after adjustment
Outlier removal (OLS)       coef -0.1512 [-0.8065, 0.5041] p=0.6500 n=296  -> fragile
Split store_id%5==0         coef  0.1460 [-1.5815, 1.8734] p=0.8662 n=60   -> fragile
Split store_id%5==1         coef -1.3005 [-22.2618, 19.6607] p=0.9015 n=60 -> fragile
Overall: "fragile rather than stable"
```

Fourteen steps, four `test_hypothesis` calls, 303,508 tokens. **The scientific conclusion
is correct.**

### The evidence-link criterion, measured

```
gate: "All 28 checkable claim(s) traced to recorded evidence."  certifiable True  confidence 1.0
tally: {('grounded','ref'): 28}
GROUNDED 28 | with id 28 | without 0
distinct evidence ids: step-0:profile_dataset, step-1:screen_leakage, step-3:test_hypothesis,
  step-5:run_python, step-8:test_hypothesis, step-10:transform_data,
  step-12:test_hypothesis, step-13:test_hypothesis, stores.csv
```

Nine distinct IDs across five tools. Every axis's number is traceable to the step that
produced it. **Prediction refuted: the robustness verdicts reach the final answer, and
they arrive carrying their evidence.**

Also working, and worth recording: the **superseding-test guard** caught that the same
pre-registered hypothesis had been adjudicated four times and refused to let a re-run
clear it — *"re-running until the answer changes is the thing pre-registration exists to
prevent."* (There is a mild tension worth noting rather than filing: a robustness protocol
is *required* to re-test on variants, and the guard reads that as re-testing. It did no
harm here because every attempt refuted.)

### The one thing still computed and not delivered

All four tests returned `REVERSAL: not_identified`, and the harness said this:

> "Conditioning on `city_size`, `footfall` inflates the standard error of the feature's
> own effect by more than 5x (variance inflation factor 14.5). The feature and the
> conditioning variables carry nearly the same information in these rows, so this
> comparison cannot say which of them the association belongs to.
> **That is a different answer from 'the control explains it'.**"

The answer then said, in its closing sentence:

> "…once we control for city size and footfall … the ad-spend effect disappears."

That is "the control explains it" — the exact reading the harness had flagged as wrong.
Searching the answer text: `not_identified` False · `identif` False · `collinear` False ·
`standard error` False · `inflat` False.

So the prediction is refuted at the headline and **partly confirmed one level down**: the
stable/fragile verdicts are delivered; the identification verdict is not. "Not
identified" and "no effect" are different conclusions and the user was handed the second.

---

## TASK 5 — CAPABILITY REACHABILITY: good inventory, wrong source, no invocation

### What I asked (project `p4-reach`, 16 steps)

> "…what capabilities can you use to verify this research question, what evidence can each
> one produce, what inputs does each need, and which paths are NOT available to you? Then
> say which capability you will use first, **and actually use it**."

### What it produced

A genuinely good inventory — ten capabilities, each with the evidence it yields and the
inputs it needs, then an unavailable list with reasons, then a selection:

```
2. rank_signals   – Evidence: ranking of features by association strength… Input: path, target
3. test_hypothesis– Evidence: statistical test … with controls and stratification … Input: path, feature, target, optional controls/stratify_by
…
Unavailable / blocked paths:
- test_precedence – Cannot establish temporal order in this cross-sectional dataset.
- fetch_source / fetch_api / web_search / open_page / read_document – no external data needed
First capability to use: `rank_signals` … with target `churned`
```

The `test_precedence` exclusion is a real, data-grounded judgement, not boilerplate.

### Both halves of the pass criterion fail

**It never invoked what it selected.** The run is **1 step** — `profile_dataset` — and
then finish. `rank_signals` was named and not called. 21,911 tokens, 2 calls.

**And the inventory is the prompt read back, not the registry.** Measured:

```
CapabilityRegistry at b19bea2 holds 21: data_transform, dataset_profile, document_read,
  external_api_fetch, hypothesis_test, inspect_rows, investigation_parse_result_block,
  investigation_rank_signals, knowledge_context, leakage_screen, map_relationships,
  model_score, model_train, page_open, precedence_test, reproduction_check,
  sandbox_execute_python, signal_publish, source_fetch, web_read_page, web_search

the answer used TOOL names (rank_signals, test_hypothesis, screen_leakage, profile_dataset)
grep "registry.describe|registry.all()|ReachabilityAudit" app/engines/agent_loop.py -> no match
```

Every name it listed is in the 30-tool enum; not one is a registry capability id; and
nothing it listed is outside the system prompt. It omitted `reproduction_check`,
`model_score` and the whole run-graph read API — the things a registry query would have
surfaced and the prompt does not mention.

**Four-question verdict: route absent as a tool.** The registry is real, populated and
audited, and there is no way to ask it anything from inside a run. The symptom is
disguised as a pass, because a model reciting its own tool list looks like a system
describing its capabilities.

---

## WHAT I COULD NOT MEASURE

- **Frequency of anything here.** Five tasks, one run each. The unsound `0.11` binding,
  the 12 blocked paper figures and the undelivered `not_identified` are each demonstrated
  once. Their *mechanisms* are structural — a matcher that binds to a step not containing
  the value, a gate with no reported-vs-measured distinction, a verdict with no delivery
  path — and those do not depend on the count.
- **Whether Task 1's product half would use the graph if a tool existed.** Untestable:
  there is no tool to decline.
- **Whether Task 5's model would query a registry if it could.** Same.
- **Task 3 through `reproduce`.** The engine was never invoked and I did not force it; the
  question asked was whether the flow works, and the flow routed around it.
