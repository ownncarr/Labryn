# FIELD_03 probes

The measurement code behind `ledgers/FIELD_03.md`, filed here rather than left
at the repo root. Standing Order 4 — *a measurement names the code it ran* — so
these are kept: the ledger's numbers are only re-checkable if the probes are.

    f03_part1.py    step-ref uptake: 7 run-units, 58 turns, 51 filed steps -> 0 uses
    f03_uptake.py   the wider re-scan (artifacts, store, workspace evidence)
    f03_f3.py       the partial-report residue (44 units, 36 blocking)
    f03_f4.py       exactly-6000 firings and which tool produced them
    f03_f5.py       the paging guard, and the truncation marker regression
    f03_f7.py       refused turns as steps, and the coverage slots they move
    f03_f8.py       refusal nesting depth and the enumerated-option opportunities
    f03_clip*.py    the clip: head, middle and tail of a long ask
    f03_part3.py    "that didn't work" and "no, that number is wrong"
    f03_corpus.py   the artifact/store/workspace census the others share
    runs/           the 7 instrumented run-units (ho-*, lp-*)
    fix/            scratch fixtures

`runs/` is the evidence for the 0.0% uptake headline. `scripts/benchmarks/
dabstep_*_run.json` is gitignored and is overwritten by re-runs, so anything
measured from those was copied out first.
