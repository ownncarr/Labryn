"""One driver for every FIELD_06 live run. Isolated, real model, real loop.

`AgentLoop(project, max_steps=..., dataset_path=...).run(objective)` is exactly
what `scripts/benchmarks/field_run.py` does; nothing here re-implements the
route.

THE ABLATION. `blank=True` wraps `AgentLoop._next_action`, which is handed the
`history` list the prompt is built from, and replaces the BODY of every turn --
everything after `result (ok):` -- with a fixed placeholder. The objective, the
schema, the tool specifications, the thought lines and the tool NAMES are left
exactly as they were. So the arm differs from its control in one thing: whether
the model can see what its own calls returned.

LIMIT, stated rather than hidden. The turn bodies are where observations appear
VERBATIM, and they are what this blanks. Blocks the harness DERIVES from those
observations -- the evidence ledger, the workspace listing, the dataset profile
-- are still assembled and still sent. So a sequence that survives blanking is
not proof the model saw nothing; it is proof the model did not need the
verbatim output of its own previous call. Every number from this probe is
therefore a LOWER bound on how much observations change the route.

    from live import run_one
    rec = run_one(domain, max_steps=12, blank=False, rep=1)
"""
from __future__ import annotations

import pathlib
import re
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

#: Everything after the `result (...):` marker of one history turn.
_BODY = re.compile(r"(result \((?:ok|FAILED|REFUSED)\):\n)(.*)", re.S)
_PLACEHOLDER = "(output withheld)"


def _blank(history: list[str]) -> list[str]:
    return [_BODY.sub(lambda m: m.group(1) + _PLACEHOLDER, h) for h in history]


def run_one(domain: dict, max_steps: int, blank: bool, rep: int,
            prefix: str = "f06", hard: bool = False) -> dict:
    """Stage `domain` in a fresh project and run the loop once. Returns a record.

    The gold answer is never passed in and never loaded here -- `fixtures.truth`
    is read by the REPORTING half, after the run is over.
    """
    import fixtures
    from app.engines.agent_loop import AgentLoop

    pid, rel = fixtures.stage(domain, prefix=prefix)
    loop = AgentLoop(pid, max_steps=max_steps, dataset_path=rel,
                     save_pipeline=False)
    if blank:
        original = loop._next_action

        def patched(objective, dataset_path, history, _o=original):
            return _o(objective, dataset_path, _blank(history))

        loop._next_action = patched          # type: ignore[method-assign]

    t0 = time.time()
    ask = fixtures.question_hard(domain) if hard else fixtures.question(domain)
    result = loop.run(ask)
    elapsed = round(time.time() - t0, 1)

    steps = [s.to_dict() if hasattr(s, "to_dict") else s
             for s in (getattr(result, "steps", None) or [])]
    gate = getattr(result, "gate", None) or {}
    return {
        "domain": domain["key"], "project": pid, "rep": rep,
        "hard": hard,
        "arm": ("blank" if blank else "full"), "maxSteps": max_steps,
        "elapsedSec": elapsed,
        "status": result.run_status,
        "stopped": result.stopped_reason,
        "detail": (result.stopped_detail or "")[:400],
        "answer": (result.answer or ""),
        "evidenceCount": getattr(result, "evidence_count", None),
        "gateRefusals": getattr(result, "gate_refusals", None),
        "certifiable": gate.get("certifiable"),
        "safe": gate.get("safe"),
        "claimsChecked": gate.get("claims_checked"),
        "blockingCount": gate.get("blocking_count"),
        "usage": getattr(result, "usage", None),
        "tools": [s.get("tool") for s in steps],
        "steps": steps,
    }
