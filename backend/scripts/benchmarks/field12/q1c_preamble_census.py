"""Q1c -- a census of the CONCRETE SUBJECTS the live preamble supplies.

BUILD_DISCOVER claim E established that `planner.SYSTEM`'s one worked example
supplied a subject (`churn`) and that it reached the final answer. The planner
is fixed. The brief says eight more live strings in `agent_loop.py` carry it.

The question this answers is not "how many times does the word appear" -- a
grep does that -- but **how many DISTINCT concrete subjects the preamble
offers**. One subject with no rival is a default; a dozen rivals are a
vocabulary, and a vocabulary teaches a shape.

Reads the live preamble through `prompt_compiler`/the module's own constant, so
what is counted is what is sent. No provider call.
"""
from __future__ import annotations

import collections
import json
import os
import pathlib
import re
import sys

sys.path.insert(0, os.getcwd())
import app.engines.agent_loop as al  # noqa: E402

OUT = pathlib.Path("scripts/benchmarks/field12/q1c_result.json")

#: Column-ish / subject-ish tokens: snake_case identifiers and the handful of
#: bare domain nouns the preamble uses as examples.
IDENT = re.compile(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b")
BARE = ("churn", "churning", "churned", "tickets", "tenure", "revenue",
        "region", "customers", "merchant")


def preamble_strings() -> list[str]:
    """Every module-level string tuple/list that is sent as preamble text."""
    found = []
    for name in dir(al):
        obj = getattr(al, name)
        if isinstance(obj, (list, tuple)) and obj and all(
                isinstance(x, str) for x in obj):
            if sum(len(x) for x in obj) > 2000:   # preamble-sized, not a flag set
                found.append((name, list(obj)))
    return found


def main() -> int:
    blocks = preamble_strings()
    out = {"blocks": [{"name": n, "lines": len(v),
                       "chars": sum(len(x) for x in v)} for n, v in blocks]}
    text = "\n".join(x for _, v in blocks for x in v)
    out["total_chars"] = len(text)

    idents = collections.Counter(IDENT.findall(text))
    bare = collections.Counter(
        {w: len(re.findall(rf"\b{w}\b", text, re.I)) for w in BARE})
    out["snake_case_identifiers_in_preamble"] = idents.most_common(25)
    out["bare_subject_nouns"] = {k: v for k, v in bare.items() if v}
    out["distinct_snake_case_identifiers"] = len(idents)
    out["churn_family_total"] = sum(
        v for k, v in bare.items() if k.startswith("churn"))

    # The ACTION_SCHEMA is a separate live surface (tool descriptions).
    schema = json.dumps(getattr(al, "ACTION_SCHEMA", {}), default=str)
    out["action_schema_chars"] = len(schema)
    out["action_schema_churn_hits"] = len(re.findall(r"churn", schema, re.I))
    out["action_schema_churn_lines"] = [
        s for s in re.findall(r"[^\"]{0,120}churn[^\"]{0,120}", schema, re.I)]

    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items()
                      if k != "snake_case_identifiers_in_preamble"}, indent=2))
    print("\ntop identifiers:", idents.most_common(15))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
