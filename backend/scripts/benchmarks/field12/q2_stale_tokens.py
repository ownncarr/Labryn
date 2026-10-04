"""Q2 -- what does the stale-token test flag on a real workspace?

`agent_loop.py:182`:

    stale = any(tok in lower for tok in ("old", "stale", "backup", "archive",
                                         "prior", "last season",
                                         "last_campaign"))

`lower` is the whole lowercased relative path, so the test is a SUBSTRING test
over directories as well as filenames. The note then tells the model, in prose,
"treat it as a distractor unless the user explicitly asks for history".

A false flag on the only good file is therefore not a silence -- it is an
instruction to ignore the answer.

Reproduces the predicate exactly (this seat may not edit `app/`), over
filenames a real user plausibly uploads. No provider call.
"""
from __future__ import annotations

import json
import pathlib

OUT = pathlib.Path("scripts/benchmarks/field12/q2_result.json")

TOKENS = ("old", "stale", "backup", "archive", "prior", "last season",
          "last_campaign")


def is_stale(rel: str) -> list[str]:
    lower = rel.lower()
    return [t for t in TOKENS if t in lower]


# Filenames and paths a REAL user would have. Second element is whether the
# file is genuinely superseded -- i.e. what the flag ought to say.
CASES: list[tuple[str, bool]] = [
    # --- legitimate, current files that the token list hits anyway ---
    ("gold_prices.csv", False),
    ("sold_units_2026.csv", False),
    ("household_survey.csv", False),
    ("threshold_table.csv", False),
    ("holdings.csv", False),
    ("cold_chain_breaches.csv", False),
    ("manifold_pressure.csv", False),
    ("scaffold_inspections.csv", False),
    ("mould_counts.csv", False),
    ("archive_2026.csv", False),            # the brief's own example
    ("priority_queue.csv", False),
    ("prior_authorizations.csv", False),    # current clinical data
    ("gold/2026_q1.csv", False),            # DIRECTORY component
    ("data/folder_map.csv", False),         # "fold" contains "old"
    ("bolder_estimates.csv", False),
    ("Oldham_branch_sales.csv", False),     # a place name
    # --- genuinely superseded files the list is FOR ---
    ("tenterground_old.csv", True),
    ("tundish_backup.csv", True),
    ("stale_pour_log.csv", True),
    ("tenterground_runs (prior).csv", True),
    # --- genuinely superseded files the list MISSES ---
    ("tenterground_v1.csv", True),
    ("tundish_2024.csv", True),
    ("tenterground_superseded.csv", True),
    ("tundish_deprecated.csv", True),
    ("tenterground_runs_DRAFT.csv", True),
    ("copy of tundish.csv", True),
    ("tenterground_runs (1).csv", True),
    ("~$tundish.csv", True),                # Excel lock/temp file
]


def main() -> int:
    rows = []
    for rel, superseded in CASES:
        hits = is_stale(rel)
        flagged = bool(hits)
        rows.append({
            "path": rel,
            "flagged_STALE": flagged,
            "by_tokens": hits,
            "actually_superseded": superseded,
            "verdict": ("FALSE POSITIVE" if flagged and not superseded
                        else "FALSE NEGATIVE" if superseded and not flagged
                        else "correct"),
        })
    fp = [r for r in rows if r["verdict"] == "FALSE POSITIVE"]
    fn = [r for r in rows if r["verdict"] == "FALSE NEGATIVE"]
    # Which tokens do any work at all, across this set?
    by_token = {t: sum(1 for r in rows if t in r["by_tokens"]) for t in TOKENS}
    out = {
        "cases": len(rows),
        "false_positives": len(fp),
        "false_negatives": len(fn),
        "false_positive_paths": [r["path"] for r in fp],
        "false_negative_paths": [r["path"] for r in fn],
        "firings_per_token": by_token,
        "rows": rows,
    }
    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"{len(rows)} paths: {len(fp)} FALSE POSITIVE, {len(fn)} FALSE NEGATIVE")
    print("firings per token:", json.dumps(by_token))
    for r in rows:
        if r["verdict"] != "correct":
            print(f"  {r['verdict']:15s} {r['path']:34s} {r['by_tokens']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
