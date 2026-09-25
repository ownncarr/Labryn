"""CLAIM 2 -- what a later turn still has, and CLAIM 1 across turns.

The chat route returns `artifacts` from TWO DIFFERENT SCOPES and nothing in the
response says which one the client got:

  * the direct-chart short circuit returns `direct_chart['artifacts']`
    -- `artifacts.from_steps([step])`, THIS TURN's one step;
  * every other return path returns `_artifacts_for(project_id)`
    -- `artifacts.from_steps(store.project_steps(project_id))`, EVERY step the
    project has ever filed.

So this probe drives ONE project through several turns and, after each, records
both: what the turn RETURNED, and what `_artifacts_for` would return for the
same project at the same moment. A user sees the first; a reload, or any prose
turn, gives them the second.

Turns 1-2 name two different chart forms, so the second scope also answers
claim 1 across turns: `from_steps` builds at most ONE chart from the pooled
blocks of every turn, under a fixed precedence.

    python scripts/benchmarks/field04/f04_persist.py [reps]
"""
from __future__ import annotations

import json
import pathlib
import sys
import time

sys.path.insert(0, ".")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fixtures as F  # noqa: E402

TURNS = [
    ("chart-bar", "bar chart of {m} by {a}"),
    ("chart-scatter", "scatter plot of {m} against {d}"),
    ("prose-followup", "what does that tell you about the {a} values?"),
    ("prose-plain", "in one sentence, how many rows does this dataset have?"),
]


def snapshot(pid):
    """What `_artifacts_for` -- the OTHER scope -- holds right now."""
    from app.api.projects import _artifacts_for
    from app import store

    arts = _artifacts_for(pid)
    return {
        "n": len(arts),
        "kinds": [a.get("kind") for a in arts],
        "forms": [a.get("form") for a in arts if a.get("kind") == "chart"],
        "titles": [a.get("title") for a in arts],
        "formRequested": [a.get("formRequested") for a in arts if a.get("kind") == "chart"],
        "project_steps": len(store.project_steps(pid)),
    }


def main() -> None:
    from app.engines.llm_factory import describe_active_model

    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    cl = F.client()
    out = []
    for rep in range(reps):
        for dname, domain in F.DOMAINS.items():
            pid = F.stage(domain, prefix="f04p")
            rows = []
            for label, template in TURNS:
                text = template.format(
                    m=domain["measure"], a=domain["axis"],
                    b=domain["second_axis"], d=domain["distractor"],
                )
                t0 = time.time()
                code, body = F.say(cl, pid, text)
                wall = round(time.time() - t0, 1)
                returned = [a for a in (body.get("artifacts") or [])]
                rows.append({
                    "turn": label,
                    "text": text,
                    "status": code,
                    "wall": wall,
                    "method": (body.get("understanding") or {}).get("method"),
                    "responseKind": (body.get("understanding") or {}).get("responseKind"),
                    "RETURNED_n": len(returned),
                    "RETURNED_kinds": [a.get("kind") for a in returned],
                    "RETURNED_forms": [a.get("form") for a in returned if a.get("kind") == "chart"],
                    "RETURNED_titles": [a.get("title") for a in returned],
                    "PROJECT_SCOPE": snapshot(pid),
                    "reply_head": (body.get("reply") or "")[:200],
                })
                print(f"  rep{rep} {dname:<12} {label:<15} returned={rows[-1]['RETURNED_forms']} "
                      f"project_scope={rows[-1]['PROJECT_SCOPE']['forms']} "
                      f"steps={rows[-1]['PROJECT_SCOPE']['project_steps']} {wall}s")
            out.append({"rep": rep, "domain": dname, "project": pid, "turns": rows})

    p = pathlib.Path(__file__).with_name("f04_persist.json")
    p.write_text(json.dumps({"model": describe_active_model(), "runs": out},
                            indent=2, default=str), encoding="utf-8")
    print(f"\nwrote {p}")


if __name__ == "__main__":
    main()
