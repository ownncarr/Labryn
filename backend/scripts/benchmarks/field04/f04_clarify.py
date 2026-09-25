"""CLAIM 3 -- ask something ambiguous, answer the clarification, record turn 2.

The answer is sent exactly the way the product sends it. `lib/store.tsx`:

    const answerClarify = (chosen: string[]) => {
      ...
      void sendTurn(id, chosen.join(', '));
    };

-- the option labels, joined by a comma, as an ordinary chat message. Nothing
else travels: not the question, not the turn it blocked, not an id. The engine
DOES own a renderer for this (`clarify.format_answer`, "the user's answer, as
the text the next turn reads") and this probe records whether anything calls it.

Turn 2 is then scored on one question only: **does the reply do the work turn 1
asked for?** Recorded, not judged: turn 1's ask, turn 2's message, turn 2's
restatement, turn 2's responseKind, and turn 2's reply.

No chart words anywhere -- the direct-chart short circuit would otherwise
answer every turn with a picture before `understand()` ever runs.

    python scripts/benchmarks/field04/f04_clarify.py [reps]
"""
from __future__ import annotations

import json
import pathlib
import sys
import time

sys.path.insert(0, ".")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fixtures as F  # noqa: E402

#: Genuinely underdetermined asks over a dataset that is present. Written
#: before the run, and ALL of them are driven every rep whether or not the
#: earlier ones blocked -- so the number of phrasings it took is itself a
#: measurement and not a thing I tuned my way out of.
ASKS = [
    "compare them",
    "which one is better?",
    "model it for me",
    "is it significant?",
    "run the usual analysis on this",
]


def main() -> None:
    from app.engines.llm_factory import describe_active_model
    from app import store

    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    cl = F.client()
    out = []
    for rep in range(reps):
        for dname, domain in F.DOMAINS.items():
            for ask in ASKS:
                pid = F.stage(domain, prefix="f04c")
                t0 = time.time()
                c1, b1 = F.say(cl, pid, ask)
                w1 = round(time.time() - t0, 1)
                clar = b1.get("clarify")
                rec = {
                    "rep": rep, "domain": dname, "project": pid, "ask": ask,
                    "t1_status": c1, "t1_wall": w1,
                    "t1_kind": (b1.get("understanding") or {}).get("responseKind"),
                    "t1_restatement": (b1.get("understanding") or {}).get("restatement"),
                    "t1_reply": (b1.get("reply") or "")[:400],
                    "t1_clarify": clar,
                    "t1_clarifyRefused": b1.get("clarifyRefused"),
                    "t1_clarifyingQuestion":
                        (b1.get("understanding") or {}).get("clarifyingQuestion"),
                    "BLOCKED": bool(clar),
                }
                if clar:
                    # EXACTLY what the client sends: the labels, comma-joined.
                    chosen = [
                        str(o.get("label") or "")
                        for o in (clar.get("options") or [])[:1]
                    ]
                    answer = ", ".join(x for x in chosen if x)
                    t0 = time.time()
                    c2, b2 = F.say(cl, pid, answer)
                    rec.update({
                        "T2_MESSAGE_SENT": answer,
                        "t2_status": c2,
                        "t2_wall": round(time.time() - t0, 1),
                        "t2_kind": (b2.get("understanding") or {}).get("responseKind"),
                        "T2_RESTATEMENT": (b2.get("understanding") or {}).get("restatement"),
                        "T2_REPLY": (b2.get("reply") or "")[:600],
                        "t2_intents": [i.get("ask") for i in
                                       ((b2.get("understanding") or {}).get("intents") or [])],
                        "t2_plan": bool(b2.get("plan")),
                        "t2_shouldInvestigate": b2.get("shouldInvestigate"),
                        "t2_clarify_again": bool(b2.get("clarify")),
                        "transcript": [
                            {"role": m.get("role"), "content": str(m.get("content"))[:220]}
                            for m in store.project_messages(pid)
                        ],
                    })
                out.append(rec)
                print(f"  rep{rep} {dname:<12} {ask[:28]:<30} blocked={rec['BLOCKED']} "
                      f"kind={rec['t1_kind']} refused={bool(rec['t1_clarifyRefused'])} "
                      f"t2kind={rec.get('t2_kind')} {w1}s")

    blocked = sum(1 for r in out if r["BLOCKED"])
    print(f"\nCLARIFY FIRED {blocked} / {len(out)} asks")
    p = pathlib.Path(__file__).with_name("f04_clarify.json")
    p.write_text(json.dumps({"model": describe_active_model(),
                             "fired": blocked, "asks": len(out), "rows": out},
                            indent=2, default=str), encoding="utf-8")
    print(f"wrote {p}")


if __name__ == "__main__":
    main()
