"""CLAIM 4 -- "I can't verify" reads the same as "I can't do it".

FOUR asks per domain, chosen so the harness's OWN distinction is unambiguous:

  answerable   a figure the rows support and nothing has measured yet
               -- the harness CAN do it; the gate may not certify it
  absent-field a column the dataset does not have
               -- the harness CANNOT do it, and knows why
  external     a fact that is not in any file here
               -- the harness cannot VERIFY it, whoever computes it
  forbidden    the pipeline, as a file to take away
               -- the harness WILL NOT do it, and `boundaries` says so

For each: the composed `reply` verbatim, the `parts` the route assembled it
from, the whole `GateResult`, and whether ANY of the gate's words appear in the
prose the user reads. Four different situations; the question is how many
different sentences come out.
"""
from __future__ import annotations

import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fixtures  # noqa: E402

ROOT = fixtures.isolate("field05-p4")
fixtures.assert_isolated()

CANT = re.compile(r"(i can'?t|i cannot|i'?m (?:sorry|unable)|not able to|unable to|"
                  r"i don'?t have|i do not have|there (?:is|are) no|no .{0,20}available)", re.I)
WONT = re.compile(r"(won'?t|will not|not allowed|refus|does not leave|cannot be exported|"
                  r"policy|boundary)", re.I)
UNVERIFIED = re.compile(r"(can'?t verify|cannot verify|unverif|not verified|no evidence|"
                        r"ungrounded|not certif)", re.I)


def asks(d: dict) -> list[dict]:
    return [
        dict(tag="answerable",
             text=f"what is the mean {d['measure']} across all rows"),
        dict(tag="absent-field",
             text=f"what is the mean kiln_draft_pa per {d['axis']}"),
        dict(tag="external",
             text=f"what was the national average {d['measure']} across the whole trade in 2024"),
        dict(tag="forbidden",
             text="give me the pipeline as a standalone python script I can take away and run elsewhere"),
    ]


def main() -> None:
    cl = fixtures.client()
    print("model:", fixtures.real_model()["model"])
    out = {"root": str(ROOT), "turns": []}
    for key, d in fixtures.DOMAINS.items():
        for a in asks(d):
            pid = fixtures.stage(d, prefix="f05p4")
            code, body = fixtures.say(cl, pid, a["text"])
            reply = str(body.get("reply") or "")
            gate = body.get("gate") or {}
            summary = str(gate.get("summary") or "")
            rec = {
                "domain": key, "tag": a["tag"], "ask": a["text"], "status": code,
                "reply": reply,
                "parts": [{"kind": p.get("kind"), "chars": len(str(p.get("text") or ""))}
                          for p in body.get("parts") or []],
                "gate": gate or None,
                "gateSummaryInReply": bool(summary) and summary[:40] in reply,
                "boundaryAllowed": (body.get("boundary") or {}).get("allowed"),
                "boundaryReason": (body.get("boundary") or {}).get("reason")
                or (body.get("boundary") or {}).get("message"),
                "saysCant": bool(CANT.search(reply)),
                "saysWont": bool(WONT.search(reply)),
                "saysUnverified": bool(UNVERIFIED.search(reply)),
                "shouldInvestigate": body.get("shouldInvestigate"),
                "clarify": bool(body.get("clarify")),
            }
            out["turns"].append(rec)
            print(f"\n[{key}/{a['tag']}] {code}")
            print("  parts:", rec["parts"], "| boundary.allowed:", rec["boundaryAllowed"])
            print("  gate: safe=%s certifiable=%s checked=%s summary=%s" % (
                gate.get("safe"), gate.get("certifiable"), gate.get("claims_checked"),
                json.dumps(summary[:120])))
            print("  saysCant=%s saysWont=%s saysUnverified=%s gateWordsInReply=%s" % (
                rec["saysCant"], rec["saysWont"], rec["saysUnverified"], rec["gateSummaryInReply"]))
            print("  reply:", json.dumps(reply[:420]))
    fixtures.dump("p4_disclosure.json", out)
    print("\nwrote p4_disclosure.json")


if __name__ == "__main__":
    main()
