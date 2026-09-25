# BUILD_UPTAKE evidence

Measurement code behind `ledgers/BUILD_UPTAKE.md` (Standing Order 4: a
measurement names the code it ran). Everything here is read-only except
`live_run.py`, which drives real runs into `workspace/upt-*` and writes
`runs/*.json`.

    opportunity.py    the recompute-opportunity rate over the FILED RUN
                      ARTIFACTS: 44 run-units, 286 steps, 16 steps (5.6%)
                      repeating an earlier succeeding call, in 6 run-units.

    opportunity_store.py
                      the same over the step store: 42 runs, 235 steps, 16
                      repeats (6.8%), 7 runs. Two corpora written by different
                      code, agreeing.

    doublejudge.py    the fingerprint-only UPPER BOUND: 64 field-level
                      comparisons over both corpora, 22 figure differences.
                      Read it only beside `gated.py` -- most of those 22 are
                      the EXISTING repeat guard's own sentence, which names a
                      step number and is already in the recorded bytes.

    gated.py          the real gate asked per repeat: `run_graph.unchanged_
                      since`, read-only, against the live graph and the files
                      still on disk, with `distill.NOT_OURS` applied exactly as
                      the code applies it. 16 repeats -> 6 `read_file` excluded
                      -> 6 the graph will not vouch for -> 4 SERVED, of which 3
                      have identical figures and 1 moves (the multiplicity
                      denominator, which is the intended fix).

    live_run.py       OBSERVER-ONLY driver. Wraps `distill.distil_history`,
                      `distill.resolve` and `AgentLoop._already_answered` to
                      RECORD what they returned and calls straight through.
                      Derived from FIELD_03's `f03_run.py` so the two rounds'
                      numbers are comparable.

    fix/              two fresh domains, telegraphy and brickworks, 0 grep hits
                      each across `ledgers/`, `app/`, `tests/`, `scripts/`
                      before use. Each question asks for the same filtered
                      aggregate twice, which is the shape that produces the
                      repeat this round is about.

    runs/            one JSON per instrumented run-unit.

The store was PINNED before anything was measured, by `sqlite3.Connection.
backup` into the session scratchpad and read `mode=ro`, because another
Architect and a Field Scientist were writing to the tree throughout:

    runs 136 / run_nodes 3422 / run_edges 5066 / projects 111 / steps 235 / mem 234

identical to FIELD_03's "after" row.

    .venv/Scripts/python.exe scripts/benchmarks/uptake/opportunity.py
    .venv/Scripts/python.exe scripts/benchmarks/uptake/gated.py <snapshot.db>
    .venv/Scripts/python.exe scripts/benchmarks/uptake/live_run.py tg-r1 \
        scripts/benchmarks/uptake/fix/telegraphy \
        scripts/benchmarks/uptake/fix/q_telegraphy.txt --steps 14
