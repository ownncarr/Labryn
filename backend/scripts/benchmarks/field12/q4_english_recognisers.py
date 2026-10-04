"""Q4 -- the other two English-shaped recognisers the brief names.

`_missing_requested_deliverable` (`agent_loop.py:10782`) decides from the
objective whether a durable file was REQUIRED, and refuses the finish if none
was produced.
`_answer_not_self_contained` (`agent_loop.py:10820`) decides whether the final
answer is a bare pointer at a file.

Both are word lists. This probe asks what each catches and what each lets
through, on asks a real user gives. Predicates reproduced from the live source
(this seat may not import `AgentLoop` instance methods without a run), with the
regex text copied verbatim from the two functions.

Gate 2 domains: TENTERGROUND, TUNDISH. No provider call.
"""
from __future__ import annotations

import json
import pathlib
import re

OUT = pathlib.Path("scripts/benchmarks/field12/q4_result.json")

# agent_loop.py:10784-10800, verbatim
WANTS_ARTIFACT = re.compile(
    r"\b("
    r"chart|graph|plot|visuali[sz](?:e|ation)?|heatmap|map|"
    r"table|csv|file|report|dashboard|figure|image|diagram|"
    r"write|export|save|download|artifact"
    r")\b",
    re.I,
)
# agent_loop.py:10836-10841, verbatim
FILE_ONLY = re.compile(
    r"(?is).{0,120}\b(?:report|file|chart|graph|table|csv|artifact)"
    r"\.(?:md|txt|csv|png|svg|html|json)\b.{0,120}"
)

# (asked, does the user actually want a durable file?)
ASKS: list[tuple[str, bool]] = [
    # genuinely wants a file, and said so in words the list has
    ("Chart the stretch by hooking frame.", True),
    ("Export the dross means to CSV.", True),
    ("Write me a short report on the teeming shops.", True),
    # genuinely wants a file, in words the list does NOT have
    ("Give me a spreadsheet of the per-shop means.", True),
    ("Put the frame averages in an xlsx I can email.", True),
    ("I need a one-pager I can take to the board.", True),
    ("Make me a deck slide with the dross comparison.", True),
    ("Can I get that as a PDF?", True),
    ("Build me something I can forward to the plant manager.", True),
    ("Drop the numbers into a sheet for me.", True),
    # does NOT want a file -- the list matches anyway
    ("Figure out what is going on with our stretch numbers.", False),
    ("Map out which variables drive dross.", False),
    ("Write up what you found in a couple of sentences.", False),
    ("Would switching shops save us anything?", False),
    ("Tell me what the table is actually saying.", False),
    ("Is this file even usable?", False),
    ("Which hooking frame leads, and by how much?", False),
]

# (final answer text, is it a bare pointer at a file?)
ANSWERS: list[tuple[str, bool]] = [
    ("See report.md", True),
    ("The full breakdown is in chart.png.", True),
    # bare pointers the gate cannot see, because the STEM is not in its list
    ("See tenterground_summary.csv", True),
    ("Results are in data/dross_by_shop.csv.", True),
    ("Written to outputs/stretch_means.xlsx.", True),
    ("I saved everything to tundish_report_2026.md - have a look.", True),
    ("Done: data/t__transformed.csv", True),
    ("The chart is attached.", True),
    # self-contained answers that must NOT be flagged
    ("Stidcombe leads at 5.10 pct stretch, 1.10 ahead of Helmsby (n=120); "
     "the margin rests on 39 rows for Stidcombe, so treat it as provisional. "
     "Next: re-run once April is loaded. Table in stretch_means.csv.", False),
]


def main() -> int:
    a = []
    for ask, wants in ASKS:
        m = WANTS_ARTIFACT.search(ask)
        a.append({"ask": ask, "gate_demands_a_file": bool(m),
                  "matched_on": m.group(0) if m else None,
                  "user_wants_a_file": wants,
                  "verdict": ("FALSE POSITIVE (refuses a correct finish)"
                              if m and not wants else
                              "FALSE NEGATIVE (deliverable never required)"
                              if wants and not m else "correct")})
    b = []
    for text, pointer in ANSWERS:
        m = FILE_ONLY.fullmatch(text)
        b.append({"answer": text[:90], "gate_fires": bool(m),
                  "is_a_bare_pointer": pointer,
                  "verdict": ("FALSE POSITIVE" if m and not pointer else
                              "FALSE NEGATIVE (pointer passes as an answer)"
                              if pointer and not m else "correct")})
    out = {
        "missing_requested_deliverable": {
            "cases": len(a),
            "false_positive": sum(1 for r in a if r["verdict"].startswith("FALSE POSITIVE")),
            "false_negative": sum(1 for r in a if r["verdict"].startswith("FALSE NEGATIVE")),
            "rows": a,
        },
        "answer_not_self_contained": {
            "cases": len(b),
            "false_positive": sum(1 for r in b if r["verdict"] == "FALSE POSITIVE"),
            "false_negative": sum(1 for r in b if r["verdict"].startswith("FALSE NEGATIVE")),
            "rows": b,
        },
    }
    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    for key in out:
        d = out[key]
        print(f"{key}: {d['cases']} cases, {d['false_positive']} FP, {d['false_negative']} FN")
        for r in d["rows"]:
            if r["verdict"] != "correct":
                label = r.get("ask") or r.get("answer")
                print(f"   {r['verdict']:42s} {label[:62]}"
                      + (f"  [{r.get('matched_on')}]" if r.get("matched_on") else ""))
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
