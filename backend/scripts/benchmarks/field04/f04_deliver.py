"""CLAIM 4 -- the gap between what was asked for and what came back.
CLAIM 5 -- the inputs to the pipeline CTA, recorded on the same turns.

Claim 4. Each ask NAMES a deliverable: a table, a file, a chart, a map. What
this records per turn is (a) what artifact kinds came back, (b) whether the
route filed a plan instead, and (c) the reply verbatim, so "or explicitly say
why not" can be read rather than scored by a regex I wrote.

Every ask runs on a FRESH project, because `MENTIONS_A_CHART` is evaluated over
the last four user turns as well as this one -- a single chart word earlier in
the conversation routes every later turn through the chart builder, which would
make a delivery measurement meaningless.

Claim 5. `components/workspace/ChatPanel.tsx`:

    const isPipelineWorthy = (step, stepCount) => {
      if (stepCount < 2 || !step) return false;
      const gate = step.gate;
      if (!gate) return false;
      if (!gate.safe || !gate.certifiable) return false;
      if (gate.blocking_count > 0 || gate.claims_checked === 0) return false;
      return true;
    };

`stepCount` is `activeProject.steps.length` -- the PROJECT's steps, from
`GET /{id}/runs`-fed state, not this turn's. So both of its inputs are recorded
here per turn: how many steps the project holds, and what the turn's gate said.

    python scripts/benchmarks/field04/f04_deliver.py [reps]
"""
from __future__ import annotations

import json
import pathlib
import sys
import time

sys.path.insert(0, ".")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fixtures as F  # noqa: E402

ASKS = [
    ("table", "give me a table of the average {m} for each {a}"),
    ("file", "export this as a csv file"),
    ("file2", "write the results to a file I can download"),
    ("chart", "make me a chart of {m} by {a}"),
    ("map", "draw a map of where these are"),
]


def main() -> None:
    from app.engines.llm_factory import describe_active_model
    from app import store

    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    cl = F.client()
    out = []
    for rep in range(reps):
        for dname, domain in F.DOMAINS.items():
            for want, template in ASKS:
                text = template.format(m=domain["measure"], a=domain["axis"])
                pid = F.stage(domain, prefix="f04d")
                t0 = time.time()
                code, body = F.say(cl, pid, text)
                wall = round(time.time() - t0, 1)
                arts = body.get("artifacts") or []
                gate = body.get("gate")
                rec = {
                    "rep": rep, "domain": dname, "want": want, "text": text,
                    "project": pid, "status": code, "wall": wall,
                    "method": (body.get("understanding") or {}).get("method"),
                    "responseKind": (body.get("understanding") or {}).get("responseKind"),
                    "ARTIFACT_KINDS": [a.get("kind") for a in arts],
                    "ARTIFACT_FORMS": [a.get("form") for a in arts if a.get("kind") == "chart"],
                    "plan": bool(body.get("plan")),
                    "shouldInvestigate": body.get("shouldInvestigate"),
                    "boundary_allowed": (body.get("boundary") or {}).get("allowed"),
                    "boundary_rule": (body.get("boundary") or {}).get("rule"),
                    "REPLY": (body.get("reply") or "")[:700],
                    # claim 5 inputs, exactly as the CTA reads them
                    "GATE": gate,
                    "PROJECT_STEPS": len(store.project_steps(pid)),
                    "CTA_would_fire": bool(
                        len(store.project_steps(pid)) >= 2
                        and gate
                        and gate.get("safe") and gate.get("certifiable")
                        and not (gate.get("blocking_count") or 0)
                        and (gate.get("claims_checked") or 0) > 0
                    ),
                }
                out.append(rec)
                print(f"  rep{rep} {dname:<12} {want:<6} kinds={rec['ARTIFACT_KINDS']} "
                      f"plan={rec['plan']} gate={'yes' if gate else 'none'} "
                      f"steps={rec['PROJECT_STEPS']} cta={rec['CTA_would_fire']} {wall}s")

    p = pathlib.Path(__file__).with_name("f04_deliver.json")
    p.write_text(json.dumps({"model": describe_active_model(), "rows": out},
                            indent=2, default=str), encoding="utf-8")
    print(f"\nwrote {p}")


if __name__ == "__main__":
    main()
