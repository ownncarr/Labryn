"""Does `clarify.resume` bind the answer the REAL client would send, on REAL
questions the live route really asked?

This is the measurement that is not noise-limited. Whether turn 2 then does
better work is a model outcome and needs ~400 runs per task to see a 10pp move
(`ledgers/LOOP.md`); whether the binding holds is deterministic given the
question, so every blocked turn is one clean observation.

Per blocked turn it records:

  * the question the route returned, in full;
  * `chosen.join(', ')` for the first option -- byte for byte what
    `lib/store.tsx` sends when the user clicks it;
  * whether `clarify.resume` binds that text against a pending record built the
    way the route change will build it;
  * the same for the whole option list (the multi-select transport);
  * and the DISTRACTOR: the same text against no pending record at all, which
    must bind nothing.

A refusal here is a real defect and is printed with the question that caused
it. The first run of the A/B found one this way -- an option label containing a
comma, shredded by a split-first binding -- which is why `resume` now tries the
whole string as one label before splitting.

    python scripts/benchmarks/clarify_resume/binds_live.py [reps]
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
    "compare them",
    "which one is better?",
    "model it for me",
    "is it significant?",
    "run the usual analysis on this",
]


def main() -> None:
    from app.engines.llm import Budget, LabrynnLLM, PromptPlan, turn_scope
    from app.engines.llm_factory import describe_active_model
    from app.engines import clarify
    from app import store

    with turn_scope("bres-ping") as sc:
        ping = LabrynnLLM(scope=sc, temperature=0).complete(
            PromptPlan(stable="Reply with exactly: PONG-8813", volatile=[]),
            budget=Budget(max_total_tokens=200, max_calls=1, scope=sc),
        )
    print("PING:", ping.ok, str(ping.text or "")[:40], flush=True)
    model = describe_active_model()
    print("MODEL:", model["provider"], model["model"], "is_mock", model["is_mock"],
          flush=True)

    reps = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    dest = pathlib.Path(__file__).with_name("binds_live.json")
    cl = F.client()
    rows = []
    for rep in range(reps):
        for dname, domain in F.DOMAINS.items():
            for ask in ASKS:
                pid = F.stage(domain)
                t0 = time.time()
                code, body = F.say(cl, pid, ask)
                clar = body.get("clarify") if code == 200 else None
                row = {"rep": rep, "domain": dname, "ask": ask, "project": pid,
                       "wall": round(time.time() - t0, 1), "blocked": bool(clar),
                       "refused": body.get("clarifyRefused") if code == 200 else None}
                if clar:
                    msgs = store.project_messages(pid)
                    last = msgs[-1]["id"]
                    q = clarify.Question.from_dict(clar)
                    rec = clarify.pending(q, task=ask, asked_in_message=last)
                    one = ", ".join(o.label for o in q.options[:1])
                    many = ", ".join(o.label for o in q.options)
                    row.update({
                        "clarify": clar,
                        "last_role": msgs[-1]["role"],
                        "sent_one": one,
                        "binds_one": clarify.resume(rec, one, last_message_id=last),
                        "binds_many": clarify.resume(rec, many, last_message_id=last),
                        # THE DISTRACTOR, every single time: the same words, no
                        # question outstanding. Must be None.
                        "binds_without_a_question":
                            clarify.resume(None, one, last_message_id=last),
                        # And a question the user scrolled past.
                        "binds_when_stale":
                            clarify.resume(rec, one, last_message_id="msg-elsewhere"),
                    })
                rows.append(row)
                dest.write_text(json.dumps({"model": model, "rows": rows}, indent=1),
                                encoding="utf-8")
                print(json.dumps({k: row.get(k) for k in
                                  ("domain", "ask", "blocked")}) +
                      (f"  one={bool(row.get('binds_one'))}"
                       f" many={bool(row.get('binds_many'))}"
                       f" distractor={row.get('binds_without_a_question')}"
                       f" stale={row.get('binds_when_stale')}" if clar else ""),
                      flush=True)

    blocked = [r for r in rows if r["blocked"]]
    print(f"\nblocked {len(blocked)} / {len(rows)}")
    print(f"bound (single click) {sum(1 for r in blocked if r['binds_one'])} /"
          f" {len(blocked)}")
    print(f"bound (all options)  {sum(1 for r in blocked if r['binds_many'])} /"
          f" {len(blocked)}")
    print("distractor bound anything:",
          sum(1 for r in blocked if r["binds_without_a_question"]))
    print("stale record bound anything:",
          sum(1 for r in blocked if r["binds_when_stale"]))
    for r in blocked:
        if not r["binds_one"] or not r["binds_many"]:
            print("REFUSED A REAL CLICK:", json.dumps(r["clarify"])[:500])
    print("wrote", dest)


if __name__ == "__main__":
    main()
