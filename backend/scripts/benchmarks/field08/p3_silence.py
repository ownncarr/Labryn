"""CLAIM C, as WALL-CLOCK GAPS between user-visible events on a real task.

TWO ROUTES, ONE DOMAIN, ONE PROVIDER, RUN ONE AT A TIME.

  ARM A, the agent route. `api/workflows.run_agent_execution` emits exactly one
  per-step event to the user -- `step_created`, from the `on_step` callback,
  AFTER the step has completed. So the user-visible event stream of that route
  IS the `on_step` callback, and this arm records `perf_counter` at the start
  and at every callback. No server is needed to measure it and none is started:
  starting one would add uvicorn's own scheduling to the number.

  ARM B, the chat route. `api/projects._progress` is the only progress emitter
  and it goes through `api.workflows.emit`. This arm calls the chat HANDLER
  in-process with `emit` replaced by a recorder, so every event the stream
  would have carried is timestamped, including the terminal reply.

WHAT A GAP MEANS. The gap before event k is how long a user stared at an
unchanged screen. The LAST gap -- from the final event to the end of the run --
is reported separately and is not a silence a user sits through on the agent
route (the run is over) but IS one on chat (the reply has not arrived).

Usage:
    python scripts/benchmarks/field08/p3_silence.py agent [out.json]
    python scripts/benchmarks/field08/p3_silence.py chat  [out.json]
    python scripts/benchmarks/field08/p3_silence.py --demo
"""
from __future__ import annotations

import asyncio
import json
import os
import pathlib
import sys
import time

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks"))
sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks", "field06"))
sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks", "field08"))

from run_artifact import result_fields

#: The task. A real analyst question with three parts, on the TANYARD domain
#: p2 already staged -- same vocabulary, so this probe adds no new domain words
#: and the grep in p2's header covers both.
ASK = ("Using the tan pit records, which tanyard bay runs the strongest liquor "
       "on average, by how much does it lead the next one, and does soak length "
       "explain any of it? Say what you measured.")


def repair_adapter() -> dict:
    """MAKE THE PROVIDER WORK AGAIN, IN THIS PROCESS ONLY, AND SAY SO.

    At HEAD, `llm_factory.DirectOpenAICompatibleChatModel` declares its fields
    with `pydantic.v1.Field` while `BaseChatModel` is a pydantic-v2 model, so
    `tool_defs` and `request_kwargs` are never resolved and hold `FieldInfo`
    objects. `if self.tool_defs:` is therefore True on every call and the body
    fails to JSON-encode: no call reaches any provider. See p4_adapter.

    This seat may not edit `app/`, and a probe that measured the resulting
    silence would be measuring a crash, not a wait. So the two defaults are
    passed EXPLICITLY, here, which p4's `demo()` shows is enough. The repair is
    recorded in the output of every run that used it, so no number below can be
    read as a measurement of HEAD-as-shipped.
    """
    import app.engines.llm_factory as F

    cls = F.DirectOpenAICompatibleChatModel
    before = type(cls(model_name="m", api_key="k",
                      base_url="http://127.0.0.1:9").tool_defs).__name__
    if before != "FieldInfo":
        # THE DEFECT IS GONE AND THIS BECOMES A NO-OP, recorded as one. A seat
        # was editing `llm_factory.py` in the shared tree while this ran, so a
        # hard assert here would turn the fix landing into a broken probe --
        # and every record below would stop saying whether a repair was needed.
        return {"applied": False, "field": "tool_defs", "before": before,
                "after": before,
                "why": "the pydantic-v1/v2 Field mismatch is no longer present"}
    original = cls.__init__

    def patched(self, **kw):
        kw.setdefault("tool_defs", [])
        kw.setdefault("request_kwargs", {})
        original(self, **kw)

    cls.__init__ = patched  # type: ignore[method-assign]
    after = type(cls(model_name="m", api_key="k",
                     base_url="http://127.0.0.1:9").tool_defs).__name__
    assert before == "FieldInfo" and after == "list", (before, after)
    return {"applied": True, "field": "tool_defs", "before": before, "after": after,
            "why": "llm_factory declares pydantic.v1 Fields on a pydantic-v2 base"}


def _gaps(marks: list[tuple[float, str]]) -> list[dict]:
    out = []
    for i in range(1, len(marks)):
        out.append({
            "afterSec": round(marks[i][0] - marks[i - 1][0], 1),
            "event": marks[i][1],
            "atSec": round(marks[i][0] - marks[0][0], 1),
        })
    return out


def _summary(marks: list[tuple[float, str]], total: float) -> dict:
    g = _gaps(marks)
    waits = [x["afterSec"] for x in g]
    tail = round(total - (marks[-1][0] - marks[0][0]), 1) if len(marks) > 1 else round(total, 1)
    worst = max(g, key=lambda x: x["afterSec"]) if g else None
    return {
        "events": len(marks),
        "totalSec": round(total, 1),
        "gaps": g,
        "longestGapSec": worst["afterSec"] if worst else None,
        "longestGapBefore": worst["event"] if worst else None,
        "tailAfterLastEventSec": tail,
        "gapsOver30s": sum(1 for w in waits if w > 30),
        "gapsOver60s": sum(1 for w in waits if w > 60),
    }


def arm_agent(domain: dict) -> dict:
    """The agent route's user-visible stream, which is `on_step` and nothing else."""
    import p2_adjudication_leak as p2
    from app.engines.agent_loop import AgentLoop

    pid, rel = p2._stage(domain)
    marks: list[tuple[float, str]] = []
    t0 = time.perf_counter()
    marks.append((t0, "run_started (the POST returns here)"))

    def on_step(step) -> None:
        marks.append((time.perf_counter(),
                      f"step_created {getattr(step, 'index', '?')} "
                      f"{getattr(step, 'tool', '?')}"))

    loop = AgentLoop(pid, max_steps=8, dataset_path=rel, on_step=on_step,
                     save_pipeline=False)
    result = loop.run(ASK)
    total = time.perf_counter() - t0
    answer = str(getattr(result, "answer", "") or "")
    return {
        **result_fields(result),
        "arm": "agent", "domain": domain["key"], "project": pid,
        "answerChars": len(answer),
        "tools": [getattr(s, "tool", "?") for s in (getattr(result, "steps", None) or [])],
        **_summary(marks, total),
    }


def arm_chat(domain: dict) -> dict:
    """The chat route's user-visible stream, which is `_progress` -> `emit`."""
    import p2_adjudication_leak as p2
    from app.api import workflows as wf
    from app.api.projects import ChatDto, chat

    pid, _rel = p2._stage(domain)
    marks: list[tuple[float, str]] = []
    t0 = time.perf_counter()
    marks.append((t0, "turn_started (the POST is in flight)"))
    original = wf.emit

    async def recording_emit(project_id, event_type, data):
        note = ""
        if isinstance(data, dict):
            note = str(data.get("chatProgress") or "")
        marks.append((time.perf_counter(), f"{event_type} {note}".strip()))
        return await original(project_id, event_type, data)

    wf.emit = recording_emit  # type: ignore[assignment]
    try:
        reply = asyncio.run(chat(pid, ChatDto(message=ASK)))
    finally:
        wf.emit = original  # type: ignore[assignment]
    total = time.perf_counter() - t0
    body = reply if isinstance(reply, dict) else {}
    text = str(body.get("reply") or body.get("message") or "")
    return {
        "arm": "chat", "domain": domain["key"], "project": pid,
        "replyChars": len(text),
        "reply": text,
        "gate": body.get("gate"),
        "parts": [p.get("kind") for p in (body.get("parts") or [])
                  if isinstance(p, dict)],
        **_summary(marks, total),
    }


def demo() -> None:
    """The gap arithmetic, on marks this file owns. No provider, no store."""
    marks = [(100.0, "a"), (101.5, "b"), (150.0, "c")]
    s = _summary(marks, 200.0 - 100.0)
    assert s["events"] == 3
    assert s["gaps"][0]["afterSec"] == 1.5
    assert s["gaps"][1]["afterSec"] == 48.5
    assert s["longestGapSec"] == 48.5 and s["longestGapBefore"] == "c"
    # The tail is measured from the LAST event to the end, not from the start.
    assert s["tailAfterLastEventSec"] == 50.0, s["tailAfterLastEventSec"]
    assert s["gapsOver30s"] == 1 and s["gapsOver60s"] == 0
    # MUTATION: one event only means the whole run was one silence.
    one = _summary([(0.0, "a")], 42.0)
    assert one["gaps"] == [] and one["tailAfterLastEventSec"] == 42.0
    assert one["longestGapSec"] is None, "a single event must not report a gap"
    print("demo ok")


def main() -> None:
    import fixtures as field06_fixtures
    import p2_adjudication_leak as p2

    arm = sys.argv[1]
    field06_fixtures.isolate("field06-field08")
    field06_fixtures.assert_isolated()
    repair = repair_adapter()
    model = field06_fixtures.real_model()   # a REAL call first, then the readout
    assert not model.get("is_mock"), f"MOCK provider: {model}"
    assert "PONG" in str(model.get("probe_reply") or ""), f"no live answer: {model}"
    domain = p2.DOMAINS[0]
    rec = arm_agent(domain) if arm == "agent" else arm_chat(domain)
    rec["model"] = model
    rec["adapterRepair"] = repair
    target = sys.argv[2] if len(sys.argv) > 2 else ""
    if target:
        pathlib.Path(target).write_text(json.dumps(rec, indent=1, sort_keys=True),
                                        encoding="utf-8")
        print("wrote " + target)
    print(f"\n== {rec['arm']}  total {rec['totalSec']}s  events {rec['events']}")
    for g in rec["gaps"]:
        print(f"   +{g['afterSec']:7.1f}s silence -> {g['event']}  (at {g['atSec']}s)")
    print(f"   +{rec['tailAfterLastEventSec']:7.1f}s silence -> END")
    print(f"   longest gap {rec['longestGapSec']}s before {rec['longestGapBefore']!r}; "
          f"{rec['gapsOver30s']} over 30s, {rec['gapsOver60s']} over 60s")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
        raise SystemExit(0)
    main()
