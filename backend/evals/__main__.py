"""`python -m evals` — run every behaviour scenario and print the report.

A separate entry point rather than an `if __name__ == "__main__"` inside
`behaviour.py`, because `evals/__init__.py` imports that module: running it as
`-m evals.behaviour` imports it twice and Python warns that the result may be
unpredictable. One module, executed once.
"""
from evals.behaviour import main

raise SystemExit(main())
