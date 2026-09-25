"""Does rejoining the answer to its question change what turn 2 does?

A/B, paired by ask and domain, fresh live project per arm:

  CONTROL    turn 2 is exactly what the product sends today --
             `chosen.join(', ')`, the option labels and nothing else.
  TREATMENT  turn 2 is `clarify.resume(...)`, the text the fix would hand the
             next turn: the ORIGINAL blocked ask, then the question, then the
             choice, built by `clarify.format_answer`.

The route is not modified. The treatment arm sends the resumed text as an
ordinary message, which is precisely what the route change would cause it to
read -- so this measures the fix's effect on the model's turn without needing
to own `api/projects.py`.

Nothing here is judged by me at run time. Every reply is recorded verbatim and
the only derived columns are counts: how many numbers the reply contains, and
whether it asked a second question. A post-hoc read of the recorded text is in
the ledger, labelled as such.

    python scripts/benchmarks/clarify_resume/ab_resume.py [reps]
"""
from __future__ import annotations

import json
import pathlib
import re
import sys
import time

sys.path.insert(0, ".")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fixtures as F  # noqa: E402

#: Genuinely underdetermined asks over a dataset that is present. Written
#: before the run and all of them driven every rep, whether or not the earlier
#: ones blocked. No chart words: the direct-chart short circuit would otherwise
#: answer with a picture before `understand()` ran.
ASKS = [
    "compare them",
    "which one is better?",
    "model it for me",
    "is it significant?",
    "run the usual analysis on this",
]

_NUM = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?![\w%])")


def _turn2_control(clar):
    """`lib/store.tsx`: `void sendTurn(id, chosen.join(', '))`."""
    return ", ".join(str(o.get("label") or "") for o in (clar.get("options") or [])[:1])


def _turn2_treatment(clar, ask, last_message_id):
    from app.engines import clarify

    q = clarify.Question.from_dict(clar)
    record = clarify.pending(q, task=ask, asked_in_message=last_message_id)
    return clarify.resume(record, _turn2_control(clar), last_message_id=last_message_id)


def _score(body):
    reply = str(body.get("reply") or "")
    u = body.get("understanding") or {}
    return {
        "kind": u.get("responseKind"),
        "restatement": u.get("restatement"),
        "reply": reply[:600],
        "numbers": len(_NUM.findall(reply)),
        "clarified_again": bool(body.get("clarify")),
        "plan": bool(body.get("plan")),
        "shouldInvestigate": bool(body.get("shouldInvestigate")),
        "artifacts": len(body.get("artifacts") or []),
    }


def main() -> None:
    from app.engines.llm import LabrynnLLM  # noqa: F401
    from app.engines.llm_factory import describe_active_model
    from app import store

    # REAL CALL BEFORE `describe_active_model()`. Without `backend/.env` on the
    # process CWD `get_llm()` returns a MOCK silently, and a run that reports
    # a model it never invoked is a run that measured nothing.
    from app.engines.llm import Budget, PromptPlan, turn_scope
    with turn_scope("bres-ping") as sc:
        ping = LabrynnLLM(scope=sc, temperature=0).complete(
            PromptPlan(stable="Reply with exactly: PONG-8813", volatile=[]),
            budget=Budget(max_total_tokens=200, max_calls=1, scope=sc),
        )
    print("PING:", ping.ok, str(ping.text or "")[:40], flush=True)
    model = describe_active_model()
    print("MODEL:", model, flush=True)

    dest = pathlib.Path(__file__).with_name("ab_resume.json")
    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    cl = F.client()
    out = []
    for rep in range(reps):
        for dname, domain in F.DOMAINS.items():
            for ask in ASKS:
                row = {"rep": rep, "domain": dname, "ask": ask}
                for arm in ("control", "treatment"):
                    pid = F.stage(domain)
                    t0 = time.time()
                    c1, b1 = F.say(cl, pid, ask)
                    row[f"{arm}_project"] = pid
                    row[f"{arm}_t1_wall"] = round(time.time() - t0, 1)
                    clar = b1.get("clarify") if c1 == 200 else None
                    row[f"{arm}_blocked"] = bool(clar)
                    if not clar:
                        continue
                    row[f"{arm}_question"] = clar.get("question")
                    msgs = store.project_messages(pid)
                    last_id = msgs[-1]["id"] if msgs else None
                    row[f"{arm}_last_message_role"] = msgs[-1]["role"] if msgs else None
                    sent = (_turn2_control(clar) if arm == "control"
                            else _turn2_treatment(clar, ask, last_id))
                    if not sent:
                        row[f"{arm}_t2_sent"] = None
                        continue
                    row[f"{arm}_t2_sent"] = sent
                    t0 = time.time()
                    c2, b2 = F.say(cl, pid, sent)
                    row[f"{arm}_t2_wall"] = round(time.time() - t0, 1)
                    row[f"{arm}_t2"] = _score(b2) if c2 == 200 else {"status": c2}
                out.append(row)
                # WRITTEN AFTER EVERY ROW, not at the end. A probe that holds
                # its whole result in memory for two hours and then loses it is
                # a probe that measured nothing.
                dest.write_text(json.dumps({"model": model, "rows": out}, indent=1),
                                encoding="utf-8")
                print(json.dumps({k: v for k, v in row.items()
                                  if k in ("rep", "domain", "ask",
                                           "control_blocked", "treatment_blocked")}),
                      flush=True)

    print("wrote", dest)


if __name__ == "__main__":
    main()
