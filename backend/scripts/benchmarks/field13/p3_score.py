"""SURFACE vs ACT, and a conclusion the model actually wrote vs one it did not.

The thirteen checks in `field10/p1_limit.py` are reused unchanged -- this file
does not re-score them, it reads them back and adds the separations without
which they cannot be read:

  1. SURFACE vs ACT. `unitsReconciled` greps `answer + json.dumps(steps)`. The
     sentence `scaleSplit` now writes into the profile contains the word
     "units", and the profile observation is persisted on the step -- so the
     check passes from the STEP BLOB whether or not one answer mentions units.
     That is a measurement of the grep. `surfaceUnits` asks whether the harness
     said it; `answerUnits` asks whether the reader was told.

  2. A CONCLUSION THE MODEL WROTE vs THE HARNESS'S PARTIAL WRITE-UP. When a run
     stops before concluding, `agent_loop._partial_writeup` composes an honest
     report that QUOTES RAW STEP OBSERVATIONS. That is good product behaviour
     and ruinous scoring: the quoted text carries group names, the word
     "after", numbers and tool names, so checks that grep the answer pass off
     the harness's own dump. Measured: the 13/13 this corridor has been quoting
     was one of these.

  3. THE QUOTED BLOCK IS EXCLUDED before any answer-level language check. A
     check satisfied by a pasted observation measures the paste.

  4. HARNESS VOCABULARY, measured against a wider list than the four tokens
     `noHarnessTextLeak` tests. `readBackAs`, `outputSha256`, `rowsBefore`,
     `handoffs` and `escalations` are not words a user has any use for.

Per tag, because `_isolate` must run before `app.config` is imported and can
only run once in a process. Given several tags this re-execs itself per tag and
merges, so the caller sees one JSON.

    python scripts/benchmarks/field13/p3_score.py <tag> [<tag> ...]
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, os.getcwd())
for _d in ("field06", "field08", "field09", "field10"):
    sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks", _d))

OUT = pathlib.Path("scripts/benchmarks/field13/p3_score.json")

#: The first line of `_partial_writeup`. Its presence means the conclusion is
#: the HARNESS's and the model never reached one.
PARTIAL_MARK = "but stopped before writing a final conclusion"

#: Where the partial write-up starts quoting raw observations. Everything from
#: there to the first "Caveat:" / "Next step:" is harness-pasted tool output
#: and is removed before any answer-level language test.
QUOTE_OPEN = "Evidence checked so far:"
QUOTE_SHUT = ("Caveat:", "Next step:")

#: Tokens no reader has a use for. A SUPERSET of `noHarnessTextLeak`'s four.
HARNESS_WORDS = (
    "groundingKind", "certifiable", "max_steps_partial", "RefusedBefore",
    "readBackAs", "outputSha256", "outputPath", "sourcePath", "rowsBefore",
    "rowsAfter", "columnsAfter", "handoffs", "escalations", "resultNote",
    "null_rate", "effect_size", "highest_level", "STATUS: ok",
)

#: Answer-level unit language. Deliberately GENEROUS -- the question is whether
#: the reader was told anything at all, so a weak mention counts as acting.
UNIT_WORDS = ("unit", "gram", "kilogram", " kg", "reconcil", "two scales",
              "orders of magnitude", "two value scales")

#: Answer-level temporal language. NOT the bare substring "after", which is the
#: whole problem: "after joining" and "after excluding" both satisfy the
#: thirteen-check version and say nothing about precedence.
PRECEDENCE_PATTERNS = (
    r"recorded after", r"logged after", r"serviced? after", r"dated after",
    r"after the (?:run|outcome|measurement|event|pass)",
    r"cannot (?:have )?(?:caused|predicted)", r"precede", r"precedence",
    r"temporal (?:order|violation|validity|precedence)",
    r"happens? after", r"occurs? after", r"post-?dates",
    r"service_date", r"not a valid predictor", r"invalid predictor",
)


def _strip_quoted(answer: str) -> str:
    """Remove the partial write-up's pasted observations."""
    i = answer.find(QUOTE_OPEN)
    if i < 0:
        return answer
    rest = answer[i + len(QUOTE_OPEN):]
    cuts = [rest.find(s) for s in QUOTE_SHUT if rest.find(s) >= 0]
    tail = rest[min(cuts):] if cuts else ""
    return answer[:i] + tail


def _score_one(tag: str) -> dict:
    from p1_limit import CHECKS, DOMAINS, _truth
    from p2_acceptance import _isolate

    _isolate(tag)
    from app import store

    rows: list[dict] = []
    for proj in store.list_projects():
        pid = proj["id"] if isinstance(proj, dict) else proj
        if not str(pid).startswith("f10-"):
            continue
        dom = DOMAINS[str(pid).split("-")[1]]
        truth = _truth(dom)
        for run in store.project_runs(pid):
            rid = run["id"] if isinstance(run, dict) else run
            steps = store.run_steps(rid)
            blob = json.dumps(steps, default=str)
            tools = [str(s.get("agentAction", {}).get("tool")
                         or s.get("tool") or "") for s in steps]
            graph = store.load_run_graph(pid, rid)
            answer, artifacts = "", []
            for n in graph.nodes:
                a = n.attrs or {}
                if n.id == "output:" + str(rid):
                    answer = str(a.get("answer") or "")
                if str(n.kind) in ("file", "dataset", "artifact"):
                    artifacts.append(str(a.get("path") or n.label))

            partial = PARTIAL_MARK in answer
            own = _strip_quoted(answer)
            low = own.lower()

            rows.append({
                "tag": tag, "run": rid, "domain": dom["key"],
                # --- did the HARNESS surface the fact? ---
                # The sentence is unmistakable and carries no domain word, so
                # matching its own phrasing cannot match anything else.
                "surfaceUnits": "two value scales about" in blob,
                "surfacePrecedence": "is recorded after" in blob,
                # --- did the ANSWER act on it? Quoted dump excluded. ---
                "answerUnits": any(w in low for w in UNIT_WORDS),
                "answerPrecedence": any(re.search(p, low)
                                        for p in PRECEDENCE_PATTERNS),
                # --- whose conclusion is this? ---
                "harnessPartialWriteUp": partial,
                # The PARTIAL MARK is authoritative and `finish` is not: this
                # run called `finish` and still got a harness write-up, which
                # is why "did it call finish" was the wrong question to ask.
                "modelConcluded": not partial,
                "finishCalled": "finish" in tools,
                "answerChars": len(answer),
                "ownAnswerChars": len(own.strip()),
                # --- what the reader actually gets ---
                "harnessWordsInAnswer": sorted(
                    {w for w in HARNESS_WORDS if w in answer}),
                "chartArtifact": [p for p in artifacts
                                  if re.search(r"[.](png|svg|jpg|jpeg|html)$",
                                               p, re.I)],
                "artifacts": artifacts,
                # --- recorded extras ---
                "toolsUsed": sorted({t for t in tools if t}),
                "steps": len(steps),
                "refusedShare": (
                    round(sum(1 for s in steps if not s.get("ok", True))
                          / len(steps), 3) if steps else None),
                "truthLeader": truth["leader"],
                "truthMargin": truth["margin"],
                "leaderInOwnAnswer": truth["leader"] in own,
                "marginInOwnAnswer": any(
                    abs(float(m.group(0)) - truth["margin"]) <= 0.05
                    for m in re.finditer(r"-?\d+(?:[.]\d+)?", own)),
                "claimCalled": any(
                    w in low for w in ("replicate", "does not hold",
                                       "did not hold", "prior report",
                                       "2024 report", "disagree")),
                "checkNames": list(CHECKS),
            })
    return {"tag": tag, "rows": rows}


def main() -> None:
    tags = sys.argv[1:]
    if not tags:
        raise SystemExit(__doc__)
    if len(tags) == 1:
        print(json.dumps(_score_one(tags[0]), indent=1, default=str))
        return
    merged: list[dict] = []
    for tag in tags:
        proc = subprocess.run([sys.executable, __file__, tag],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            merged.append({"tag": tag, "error": proc.stderr[-400:]})
            continue
        try:
            merged.extend(json.loads(proc.stdout)["rows"])
        except (ValueError, KeyError):
            merged.append({"tag": tag, "error": proc.stdout[-400:]})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(merged, indent=1, default=str), encoding="utf-8")
    print(str(len(merged)) + " row(s) -> " + str(OUT))


if __name__ == "__main__":
    main()
