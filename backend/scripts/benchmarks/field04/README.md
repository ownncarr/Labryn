# FIELD_04 probes

The measurement code behind `ledgers/FIELD_04.md`. Standing Order 4 — *a
measurement names the code it ran* — so these are kept: the ledger's numbers are
only re-checkable if the probes are.

Every one drives the **live** route (`POST /api/projects/{id}/chat` through
FastAPI's TestClient) against the **live** store, not a tmpdir. Project ids are
prefixed `f04*` so the store delta is attributable.

    fixtures.py     the two fresh Gate-2 domains (MILLWRIGHT, LACQUERWARE) and
                    the shared driver. Domain selection and the rejected-as-
                    spent list are in its docstring.

    f04_forms.py    CLAIM 1. 13 chart forms x 2 domains, one fresh project
                    each. Records requested -> resolve_form -> client form ->
                    whether BarChart.tsx has a branch -> formRequested.
                    Result: 6 of 13 collapse to grouped-bar, 0/26 disclosed.

    f04_persist.py  CLAIM 2 + 4C. One project, four turns, recording BOTH
                    artifact scopes after each: what the turn returned and what
                    `_artifacts_for(project)` holds.

    f04_reappear.py CLAIM 2, the divergence. Scatter then bar then six prose
                    turns — the order in which the two scopes come apart, and
                    the turn on which the sticky chart gate lets go.

    f04_clarify.py  CLAIM 3. Five ambiguous asks written before the run, all
                    driven every rep. Answers the clarification exactly as
                    `lib/store.tsx:answerClarify` does (labels, comma-joined)
                    and records what turn 2 did with turn 1's task.

    f04_deliver.py  CLAIM 4 + 5. Table / file / chart / map asks, fresh project
                    each, plus both inputs to the pipeline CTA per turn.

    f04_wording.py  CLAIM 4, the smallest failing behaviour. One measurement,
                    two wordings ("table" vs "bar chart"), same file.

    f04_cta.py      CLAIM 5. Two chart turns then six prose turns, recording
                    `isPipelineWorthy`'s two inputs every turn. NOTE the
                    in-file comment: a first pass read the step count from the
                    LIST route, which sends `summary=True` and therefore
                    `steps=[]` by design. It reads the DETAIL route now.

`f04_*.json` beside each script is that script's output and is overwritten by a
re-run. Anything the ledger quotes was read out of these files at the time.

Run from `backend/` with `.venv/Scripts/python.exe`, e.g.

    .venv/Scripts/python.exe scripts/benchmarks/field04/f04_wording.py 3

Each writes to the live store. Counts before and after this round are in
`ledgers/FIELD_04.md` under PROVENANCE.
