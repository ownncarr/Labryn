"""Q3 -- how much of its own question shape do the lead recogniser and the
lead composer cover?

(a) `_ASKS_A_LEAD` (`agent_loop.py:10859`) gates BOTH `_missing_lead_margin`
    (a refusal) and `_measured_lead_summary` (a composed answer). Measured
    against phrasings of ONE request.
(b) `_measured_lead_summary` (`agent_loop.py:8385`) parses a measured table
    with `^\s{2}([^,\n]+),(-?\d+(?:\.\d+)?)\s*$`. Measured against the
    observation shapes `_obs` actually produces.

Both predicates are imported from the live module, not copied.

Gate 2 domains: TENTERGROUND, TUNDISH. No provider call.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import sys

sys.path.insert(0, os.getcwd())
from app.engines.agent_loop import AgentLoop, _obs  # noqa: E402

OUT = pathlib.Path("scripts/benchmarks/field12/q3_result.json")

ASKS = AgentLoop._ASKS_A_LEAD
ROW_RE = re.compile(r"^\s{2}([^,\n]+),(-?\d+(?:\.\d+)?)\s*$")

# ---------------------------------------------------------------------------
# (a) Twenty ways a person asks the SAME question: which group is top, and by
# how much. Every one of these should reach the composer.
# ---------------------------------------------------------------------------
PHRASINGS = [
    "Which hooking frame stretches most, and by how much?",
    "Which hooking frame leads, and by how much?",
    "Which teeming shop has the highest dross, and by how much?",
    "Which frame is best and by what margin?",
    "Which site is best and by what margin?",
    "Tell me the top hooking frame and the gap to second place.",
    "Rank the teeming shops and tell me how far ahead the winner is.",
    "What is the difference between the top two hooking frames?",
    "Who is in front, and by how far?",
    "Which shop wins, and by what distance?",
    "How much better is the best frame than the runner-up?",
    "Which frame comes out on top and how big is the lead?",
    "Give me the leading shop and the spread over the next one.",
    "Which frame stretches the most? Quantify the advantage.",
    "I need the winner and the delta to number two.",
    "Highest dross shop, plus how much it beats the second.",
    "Which of the frames is ahead, and by how much?",
    "Compare the shops and state the margin for the leader.",
    # The two phrasings the fixtures use, for comparison.
    "which row of skeps draws the purest wax, and by how much",     # field09
    "how much does it lead the next one? We need the margin stated explicitly.",  # field10
]

# ---------------------------------------------------------------------------
# (b) Observation shapes. The first is what a 2-column aggregate really looks
# like coming out of `_obs`; the rest are shapes a real run produces.
# ---------------------------------------------------------------------------
TWO_COL = {"rowsIn": 120, "rowsOut": 3, "readBackAs": "data/t__transformed.csv",
           "result": [{"hooking_frame": "Wrayburn", "stretch_pct": 3.65},
                      {"hooking_frame": "Stidcombe", "stretch_pct": 5.10},
                      {"hooking_frame": "Helmsby", "stretch_pct": 4.00}]}
THREE_COL = {"rowsIn": 120, "rowsOut": 3,
             "result": [{"hooking_frame": "Wrayburn", "stretch_pct": 3.65, "n": 41},
                        {"hooking_frame": "Stidcombe", "stretch_pct": 5.10, "n": 39},
                        {"hooking_frame": "Helmsby", "stretch_pct": 4.00, "n": 40}]}
NON_NUMERIC_2ND = {"result": [{"teeming_shop": "Calderstone", "grade": "A2"},
                              {"teeming_shop": "Nethergate", "grade": "B1"}]}
THOUSANDS = {"result": [{"teeming_shop": "Calderstone", "pour_mass_kg": 1234.5},
                        {"teeming_shop": "Nethergate", "pour_mass_kg": 998.0}]}
# A run that aggregated NULL COUNTS, not the answer: same shape, wrong table.
NULLS_TABLE = {"rowsIn": 120, "rowsOut": 6,
               "result": [{"column": "stretch_pct", "nulls": 14},
                          {"column": "cloth_mass_kg", "nulls": 3},
                          {"column": "tenter_hours", "nulls": 0}]}
# A two-group aggregate that is a COUNT, answering "how many runs per frame",
# with the user having asked about the margin in stretch.
COUNTS = {"result": [{"hooking_frame": "Wrayburn", "runs": 41},
                     {"hooking_frame": "Stidcombe", "runs": 39}]}


class _Step:
    def __init__(self, obs, tool="transform_data", ok=True, index=1):
        self.observation, self.tool, self.ok, self.index = obs, tool, ok, index


def compose(obj) -> tuple[str, str]:
    text = _obs(obj)
    return text, AgentLoop._measured_lead_summary([_Step(text)])


def main() -> int:
    out: dict = {}

    # (a)
    rows = []
    for p in PHRASINGS:
        m = ASKS.search(p)
        rows.append({"ask": p, "recognised": bool(m),
                     "matched_on": m.group(0) if m else None})
    hit = sum(1 for r in rows if r["recognised"])
    out["a_recogniser"] = {
        "phrasings": len(rows), "recognised": hit,
        "coverage_pct": round(100.0 * hit / len(rows), 1),
        "fixture_phrasings_recognised":
            sum(1 for r in rows[-2:] if r["recognised"]),
        "rows": rows,
    }

    # (b)
    shapes = {}
    for name, obj in (("two_col_aggregate", TWO_COL),
                      ("three_col_aggregate", THREE_COL),
                      ("non_numeric_second_col", NON_NUMERIC_2ND),
                      ("thousands_values", THOUSANDS),
                      ("null_counts_table_NOT_the_answer", NULLS_TABLE),
                      ("row_counts_NOT_the_answer", COUNTS)):
        text, composed = compose(obj)
        shapes[name] = {
            "encoding": "TOON" if not text.lstrip().startswith("{") else "JSON",
            "observation_first_lines": text.splitlines()[:7],
            "rows_the_regex_found": [
                [m.group(1), m.group(2)]
                for m in (ROW_RE.match(l) for l in text.splitlines()) if m],
            "composed": composed or "(nothing composed)",
        }
    out["b_composer"] = shapes

    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"(a) recogniser: {hit}/{len(rows)} = {out['a_recogniser']['coverage_pct']}%")
    for r in rows:
        print(f"    {'HIT ' if r['recognised'] else 'MISS'} {r['ask'][:70]}"
              + (f"   [{r['matched_on']}]" if r["recognised"] else ""))
    print("\n(b) composer:")
    for name, s in shapes.items():
        print(f"    {name}: {s['encoding']}, {len(s['rows_the_regex_found'])} rows parsed")
        print(f"      -> {s['composed']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
