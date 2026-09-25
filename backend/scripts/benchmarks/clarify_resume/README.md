# clarify_resume — does rejoining an answer to its question change turn 2?

Probes for `ledgers/BUILD_RESUME.md` (FIELD_04 claim 3, *clarification does not
continue*). Nothing here is a test; nothing here runs in CI. The regressions for
this build are `tests/test_clarify_resumes_the_task_it_asked_about.py` and
`tests/test_a_clarify_question_survives_the_turn_that_asked_it.py`, and they use
no model at all.

## Files

    fixtures.py     two fresh domains and the live-route driver they share
    ab_resume.py    the A/B, and the only thing that calls a model
    ab_resume.json  its output, rewritten after EVERY row

## Run it

```
cd backend
.venv/Scripts/python.exe -u scripts/benchmarks/clarify_resume/ab_resume.py [reps]
```

`backend/.env` is gitignored and read relative to the process CWD — run this
from `backend/`, not from here. Without it `get_llm()` returns a MOCK
**silently**, so the script makes a real call and prints its answer BEFORE it
prints `describe_active_model()`. A run whose log does not begin with
`PING: True PONG-8813` measured nothing.

It drives the LIVE store, on purpose: the question is what the product does.
Every project it creates is named `bres-<hex>`, so the delta is attributable.

## What it measures

Paired by domain and ask, fresh live project per arm:

* **CONTROL** — turn 2 is exactly what the product sends today,
  `chosen.join(', ')` from `lib/store.tsx`: the option labels and nothing else.
* **TREATMENT** — turn 2 is `clarify.resume(...)`, the text the fix hands the
  next turn: the original blocked ask, the question, and the choice.

The route is **not modified**. The treatment arm sends the resumed text as an
ordinary message, which is precisely what the route change would cause
`understand()` to read — so this measures the fix without owning
`api/projects.py`.

## Read the numbers with the noise floor in hand

`ledgers/LOOP.md`: three tasks is this system's noise floor, and detecting a
+10pp change needs roughly 400 runs per task. Only some asks block at all
(FIELD_04 measured 6 of 20), and **both arms must block on the same ask to make
a pair**, so a short run yields very few. A handful of pairs is not evidence
that the fix improves turn 2, and the ledger says so rather than quoting it as
one. What this probe can honestly establish is the block RATE on two domains
neither the build nor FIELD_04 had seen.

## Gate 2 — the two domains, and what was rejected

**KARST** (a cave survey: `doline`, `conduit`, `chamber`) and **SADDLERY** (a
saddler's bench: `girth`, `stirrup`, `stitches`). 0 hits each across every file
in `ledgers/`. Rejected as spent, having grepped non-zero: peat 53, kiln 27,
foundry 20, reed 18, sump 14, philately 6, bellfound 5, farrier 5, creamery 5,
thatch 4, basketry 4, windmill 4, affinage 3, orrery 3, hydroponic 3,
marquetry 3, rennet 2, bookbind 2, loom 2, dyehouse 2, escapement 1, saddle 1 —
plus `millwright` and `lacquerware`, which FIELD_04 spent this round.

Both domains carry a distractor numeric column that is also the
`targetCandidate`, so a route that stops reading the turn and falls through to
the target cannot pass by accident.
