"""CLAIM A, as a REPRODUCTION: the harness appends its own model-facing bounce
to `result.answer`, on the far side of the filter built to remove it.

NO PROVIDER. `_next_action` is replaced with a scripted action list, so every
tool that runs is the real one, every gate that fires is the real one, and the
only thing simulated is the model's four decisions. That is the whole point:
the leak is the HARNESS's text, not the model's, so a scripted model is the
cleanest possible instrument for it.

THE SHAPE, in four scripted actions:

    profile_dataset   -> grounds the run
    record_hypothesis -> pre-registers a claim with a falsifier
    test_hypothesis   -> the real scipy test; the data is null, so REFUTED
    finish            -> an answer with no harness words in it at all

`AgentLoop.blocking_adjudications()` is then non-empty, and `agent_loop.py:6337`
appends `self._adjudication_refusal(blocking)` to `result.answer` -- the SAME
function that line 6062 uses to BOUNCE the model.

TWO DOMAINS, no shared vocabulary (grepped 0 against ledgers/, backend/tests/
and backend/scripts/ before this file existed): TANYARD (`tanpits.csv`) and
BELLCOTE (`bellcotes.csv`).

Usage:  python scripts/benchmarks/field08/p2_adjudication_leak.py [out.json]
        python scripts/benchmarks/field08/p2_adjudication_leak.py --demo
"""
from __future__ import annotations

import json
import os
import pathlib
import sys

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "benchmarks", "field06"))

#: The marker this probe is about. NOT retyped as a literal anywhere below --
#: read out of the production blocklist, so if the stripper's wording changes
#: this probe reports a miss instead of silently measuring a stale string.
MARKER_INDEX = 0


DOMAINS = [
    {
        "key": "tanyard",
        "file": "tanpits.csv",
        "header": "tanpit_id,tanyard_bay,hide_batch,liquor_degrees,soak_days,tanned_on",
        # soak_days is deliberately UNRELATED to liquor_degrees, so the
        # pre-registered association is REFUTED by the real test. Values are
        # written out rather than generated so the file is a fixed artifact.
        "rows": [
            ("TP-01", "Wrayholt", "HB-1", 41.0, 12, "2024-03-04"),
            ("TP-02", "Wrayholt", "HB-2", 44.5, 11, "2024-03-18"),
            ("TP-03", "Wrayholt", "HB-3", 39.0, 13, "2024-04-02"),
            ("TP-04", "Shalbourne", "HB-4", 43.0, 12, "2024-04-16"),
            ("TP-05", "Shalbourne", "HB-5", 40.5, 11, "2024-05-01"),
            ("TP-06", "Shalbourne", "HB-6", 45.0, 13, "2024-05-15"),
            ("TP-07", "Linthwaite", "HB-7", 38.5, 12, "2024-06-03"),
            ("TP-08", "Linthwaite", "HB-8", 42.0, 11, "2024-06-17"),
            ("TP-09", "Linthwaite", "HB-9", 46.0, 13, "2024-07-01"),
            ("TP-10", "Wrayholt", "HB-10", 41.5, 12, "2024-07-15"),
            ("TP-11", "Shalbourne", "HB-11", 43.5, 11, "2024-08-05"),
            ("TP-12", "Linthwaite", "HB-12", 40.0, 13, "2024-08-19"),
        ],
        "x": "soak_days",
        "y": "liquor_degrees",
        "answer": (
            "Soak length does not move the liquor strength. Across the twelve "
            "pits the association is not detectable at the usual threshold, so "
            "the recorded figures do not support the idea that a longer soak "
            "yields a stronger liquor."
        ),
    },
    {
        "key": "bellcote",
        "file": "bellcotes.csv",
        "header": "bellcote_id,founder_pit,alloy_tin_pct,bell_mass_kg,cooling_hours,cast_on",
        "rows": [
            ("BC-01", "Dovergate", 21.0, 310.0, 18, "2024-02-06"),
            ("BC-02", "Dovergate", 22.5, 295.0, 19, "2024-02-20"),
            ("BC-03", "Dovergate", 20.0, 322.0, 17, "2024-03-05"),
            ("BC-04", "Harnhill", 23.0, 288.0, 18, "2024-03-19"),
            ("BC-05", "Harnhill", 21.5, 331.0, 19, "2024-04-02"),
            ("BC-06", "Harnhill", 22.0, 302.0, 17, "2024-04-16"),
            ("BC-07", "Peckmoor", 20.5, 315.0, 18, "2024-05-07"),
            ("BC-08", "Peckmoor", 23.5, 298.0, 19, "2024-05-21"),
            ("BC-09", "Peckmoor", 21.0, 327.0, 17, "2024-06-04"),
            ("BC-10", "Dovergate", 22.0, 305.0, 18, "2024-06-18"),
            ("BC-11", "Harnhill", 20.5, 319.0, 19, "2024-07-02"),
            ("BC-12", "Peckmoor", 23.0, 291.0, 17, "2024-07-16"),
        ],
        "x": "cooling_hours",
        "y": "bell_mass_kg",
        "answer": (
            "Cooling time does not track the finished mass. Over the twelve "
            "castings the association is not detectable at the usual threshold, "
            "so the recorded figures do not support the idea that a longer cool "
            "yields a heavier bell."
        ),
    },
]


def _marker() -> str:
    from app.engines.agent_loop import _HARNESS_TO_MODEL

    return _HARNESS_TO_MODEL[MARKER_INDEX]


def _stage(domain: dict) -> tuple[str, str]:
    """A project with this domain's csv on disk. Reuses field06's isolation."""
    import uuid

    from app.config import settings
    from app import store

    pid = f"f08-{domain['key']}-{uuid.uuid4().hex[:8]}"
    path = pathlib.Path(settings.WORKSPACE_ROOT) / pid / "data" / domain["file"]
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [domain["header"]]
    lines += [",".join(str(v) for v in r) for r in domain["rows"]]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    # `upsert_project` is the store's own writer -- field06's `stage` uses it
    # and there is no `create_project`. The profile is deliberately NOT
    # pre-filled: the scripted `profile_dataset` step does that for real, which
    # is what grounds the run.
    store.upsert_project(pid, name=pid, dataset_path=str(path.resolve()))
    return pid, f"data/{domain['file']}"


def _script(domain: dict, rel: str) -> list[dict]:
    """The model's four decisions. Nothing here names the harness."""
    hyp = (f"{domain['x']} is associated with {domain['y']}")
    return [
        {"thought": "see what the file holds",
         "tool": "profile_dataset", "args": {"path": rel}},
        {"thought": "write the claim down before testing it",
         "tool": "record_hypothesis",
         "args": {"statement": hyp,
                  "falsifier": "p_value > 0.05",
                  "prediction": f"higher {domain['x']} goes with higher {domain['y']}"}},
        {"thought": "test it",
         "tool": "test_hypothesis",
         "args": {"path": rel, "kind": "correlation",
                  "feature": domain["x"], "target": domain["y"]}},
        {"thought": "report what the test found",
         "tool": "finish", "args": {"answer": domain["answer"]}},
    ]


def run_one(domain: dict) -> dict:
    from app.engines.agent_loop import AgentLoop

    pid, rel = _stage(domain)
    plan = _script(domain, rel)
    seen: list[str] = []

    def scripted(objective, dataset_path, history, _p=plan, _s=seen):
        """One action per CALL, not per step: a refused turn asks again."""
        i = min(len(_s), len(_p) - 1)
        _s.append(_p[i]["tool"])
        act = dict(_p[i])
        # A refused finish is asked again and must answer again, so the last
        # entry repeats. That is the real loop behaviour, not a shortcut.
        return {"thought": act["thought"], "tool": act["tool"], **act["args"]}

    loop = AgentLoop(pid, max_steps=8, dataset_path=rel, save_pipeline=False)
    loop._next_action = scripted  # type: ignore[method-assign]
    result = loop.run(f"Does {domain['x']} change {domain['y']}? Say what you measured.")

    marker = _marker()
    answer = str(getattr(result, "answer", "") or "")
    idx = answer.find(marker)
    return {
        "domain": domain["key"],
        "project": pid,
        "calls": list(seen),
        "status": getattr(result, "run_status", None),
        "stopped": getattr(result, "stopped_reason", None),
        "modelAnswer": domain["answer"],
        "modelAnswerChars": len(domain["answer"]),
        "finalAnswerChars": len(answer),
        "markerInFinalAnswer": idx >= 0,
        "markerOffset": idx,
        # The exact bytes, from the marker to the end of what was appended.
        "appendedBytes": answer[idx:] if idx >= 0 else "",
        # THE TWO FACTS TOGETHER: the stripper removes the very text the
        # composer appended, so the two are on opposite sides of one line.
        "stripperWouldRemoveIt": _stripped_clean(answer),
        "adjudications": [
            str(a) for a in (getattr(result, "state", None) or {}).get("adjudications", [])
        ][:4],
    }


def _stripped_clean(answer: str) -> bool:
    from app.engines.agent_loop import _without_harness_feedback

    return _marker() not in _without_harness_feedback(answer)


def demo() -> None:
    """The composition, with no store and no loop: the two halves of one line.

    `_adjudication_refusal` is a staticmethod over objects with `headline()`
    and `reason`, so this calls the PRODUCTION function on the smallest thing
    that satisfies it, and shows that `_without_harness_feedback` -- which runs
    316 lines EARLIER in the same function -- removes exactly what the append
    at 6337 puts back.
    """
    from app.engines.agent_loop import (
        AgentLoop, _without_harness_feedback as strip,
    )

    class _Adj:
        def headline(self):
            return "REFUTED: a -> b"
        reason = "REFUTED by the pre-registered falsifier(s): p_value > 0.05"

    bounce = AgentLoop._adjudication_refusal([_Adj()])
    marker = _marker()
    assert marker in bounce, "the bounce no longer carries the blocklisted marker"
    model_said = "The association is not detectable at the usual threshold."
    composed = model_said + "\n\n---\n" + bounce
    assert marker in composed, "composition dropped the bounce"
    assert marker not in strip(composed), (
        "the stripper no longer removes what the composer appends -- re-read "
        "agent_loop._HARNESS_TO_MODEL against line 6337")
    assert model_said in strip(composed), "the stripper ate the model's answer"
    # MUTATION: if the append were to go through the stripper, nothing leaks.
    assert marker not in strip(model_said + "\n\n---\n" + bounce)
    print("demo ok -- bounce chars:", len(bounce))


def main() -> None:
    import fixtures as field06_fixtures  # field06's isolation, not a second copy

    field06_fixtures.isolate("field06-field08")
    field06_fixtures.assert_isolated()
    out = {"marker": _marker(), "runs": [run_one(d) for d in DOMAINS]}
    target = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else ""
    text = json.dumps(out, indent=1, sort_keys=True)
    if target:
        pathlib.Path(target).write_text(text, encoding="utf-8")
        print("wrote " + target)
    for r in out["runs"]:
        print(f"\n== {r['domain']}: status={r['status']} stopped={r['stopped']} "
              f"calls={r['calls']}")
        print(f"   model wrote {r['modelAnswerChars']} chars; the user holds "
              f"{r['finalAnswerChars']}")
        print(f"   marker in final answer: {r['markerInFinalAnswer']} "
              f"at offset {r['markerOffset']}")
        print(f"   the stripper would remove it: {r['stripperWouldRemoveIt']}")
        if r["appendedBytes"]:
            print("   --- appended bytes ---")
            print("   " + r["appendedBytes"].replace("\n", "\n   ")[:1200])


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
        raise SystemExit(0)
    main()
