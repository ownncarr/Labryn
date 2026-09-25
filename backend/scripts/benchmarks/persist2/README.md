# persist2 — the persistence audit, and the one defect it found

Four read-only probes. **Every one of them opens the live store `mode=ro`** and
none of them writes a row anywhere. Run them with the repository venv:

    backend/.venv/Scripts/python.exe scripts/benchmarks/persist2/<name>.py

The database path is hard-coded to this machine's state root
(`%LOCALAPPDATA%\Labrynn\state\labrynn.db`), deliberately: pointing them at
`store.db_path()` would follow `WORKSPACE_ROOT`, and every probe that did that
in this project ended up measuring an empty tmpdir and reporting the absence as
a property of the product. That is the mistake `BUILD_VIZ2` made about chart
forms and `FIELD_04` corrected.

| probe | answers |
|---|---|
| `audit_six_ways.py` | For run / step / artifact / chart / evidence ref / clarification: does a table or column exist, is it written, is it read. Plus the model-per-turn count and the `messages` census. |
| `where_is_the_chart.py` | Where a chart actually lives. The answer is NOT a column: `chart_form` is inside `steps.payload.stdout`, between `<<<LABRYNN_RESULT>>>` markers. A `LIKE '%"form"%'` scan over every JSON column in the store returns 0, which is how a census can miss 599 recorded charts. |
| `reconstruct_filed_tuple.py` | For all 291 runs, which of the eight filed fields can be rebuilt from the store, and from WHICH carrier — state blob, output node, or a plain column. "NOWHERE" is the interesting column. |
| `price_the_change.py` | The byte cost of this round's fix: +7 bytes per produced-file node, no new row, no new node, no new key. |

## What they measured, 2026-09-25

    runs 291   steps 426 over 197 runs   messages 557   gate_results 134
    run_nodes 4,004   run_edges 6,014   plans 34
    pipelines 0   pipeline_runs 0   models 0   hypotheses 0   signals 0

    148 of 291 runs (every run the chat route created) hold ZERO graph nodes
    messages.step_id is NULL on 557 of 557 rows
    785 of 785 llm_call nodes carry provider + model + isMock
    4 of 13 produced-file nodes were filed raw_data/assumed  <- the fix

See `ledgers/BUILD_PERSIST2.md` for what was built, what was refused and on
what number.

## The state-blob readers, measured (added after the first pass)

`reconstruct_filed_tuple.py` shows WHERE each filed field lives. The readers
that lift a key out of `run["state"]` without the output-node fallback read a
fact about the WRITER as a fact about the run:

    api/projects.py  stepCount = len(state["steps"])   0 for 285 of 291 runs,
                                                       280 of which HAVE steps
    api/runs.py      pipelineId / pipelineNote         present on 4 of 291
    handoff.py       state["preRegistration"]          present on 4 of 291
    handoff.py       state["bindings"]["cites"]        present on 0 of 291

`run_graph.record_result` saves `result.state` (the per-run counters) to that
column; `api/workflows` saves `{**result.to_dict(), ...}`. Two writers, one
column, two meanings. `api/runs.py:230` is the one reader that already prefers
the output node and says so.
