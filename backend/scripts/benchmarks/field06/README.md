# FIELD_06 probes — AGENT 1, FIELD SCIENTIST

Evidence only. Nothing here proposes or applies a fix, and nothing outside this
directory and `ledgers/FIELD_06.md` was written by this seat.

    traces.py           every AGENT trace this repo holds, from both places it
                        keeps them (live store `steps.payload.agentAction`, and
                        the committed run artifacts under scripts/benchmarks).
                        Read-only, `mode=ro` URI.
    fixtures.py         GUNFLINT + OASTHOUSE, two fresh domains sharing no
                        vocabulary (GATE 2), their two task forms, and the
                        ground truth computed from their own rows.
    live.py             the one driver every live probe uses. Isolated to a
                        tmpdir; `blank=True` is the observation ablation.

    p_a_dependence.py   CLAIM A, corpus half: does a step's action depend on
                        the previous step's observation?
    p_a_ablation.py     CLAIM A, causal half: blank the observations, compare
                        between-arm divergence with within-arm divergence.
    p_b_refusals.py     CLAIM B: which finish-door checks have ever fired, and
                        what `certifiable` says on the agent route.
    p_c_ungrounded.py   CLAIM C: all 20 `ungrounded` runs, read.
    p_d_deliberation.py CLAIM D: same task, three step ceilings, graded.

Each writes its `.json` beside itself. Those files ARE the evidence; the
ledger quotes them and does not restate them.

Run anything live with the repo venv, from `backend/`:

    .venv/Scripts/python.exe scripts/benchmarks/field06/p_b_refusals.py

The live probes repoint `WORKSPACE_ROOT` and `LABRYNN_STATE_DIR` at a tmpdir
before `app.config` is imported and refuse to start if they did not
(`fixtures.assert_isolated`). `scripts/benchmarks/field05/corpus.py` proves the
live corpus did not move.
