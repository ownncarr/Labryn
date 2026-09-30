"""CLAIM B: which finish-door checks have ever fired, and what `certifiable` says.

The finish door asks sixteen questions before it lets a run end (the ROADMAP
calls them thirteen; the list below is what `agent_loop.run` actually composes,
counted from the source at `blocking = self.blocking_adjudications()`). A check
that never fires is not protecting anything, so this counts firings rather than
re-reading the code.

THREE SOURCES, because no single one can answer it:

  1. `runs.state` in the live store -- 137 agent runs carry the door's own
     counters (`gate_refusals`, `rate_refusals`, `reading_refusals`,
     `finish_bounced`, `abstention_bounced`, `sensitivity_clashes`,
     `rate_clashes`). These are exact and they are ALL the store keeps.
  2. The committed run artifacts under `scripts/benchmarks/**`, whose `steps`
     DO carry the refusal text, so a firing can be attributed to the check
     that wrote it by that check's own opening bytes.
  3. `gate` rows on the same artifacts, for the agent-route equivalent of the
     chat route's "certifiable was False on 22 of 22".

SIGNATURES ARE THE CHECK'S OWN FIRST LINE, copied from `agent_loop.py` at the
line each `def` occupies. They are matched against observation text, never
against code, so a signature that has drifted from its function shows up as a
check with zero firings rather than as a silent miscount -- which is why the
line numbers are recorded beside each one.

    python scripts/benchmarks/field06/p_b_refusals.py
"""
from __future__ import annotations

import collections
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import traces  # noqa: E402

#: check name -> (agent_loop.py line of its `def`, opening bytes it emits)
SIGNATURES: dict[str, tuple[int, tuple[str, ...]]] = {
    "_finish_with_no_answer": (9621, (
        "REFUSED. You called finish with no `answer`.",
        "REFUSED. You declared the question unanswerable, and the answer")),
    "_abstained_on_a_measurement": (9891, (
        "something and then reported no answer.",)),
    "_abstained_against_the_profile": (9724, (
        "REFUSED. You reported that the data does not carry something, and",)),
    "_adjudication_refusal": (9025, (
        "ADJUDICATION (the harness, not you): a pre-registered hypothesis cannot be",)),
    "_unadjudicated_reproduction": (10372, (
        "REPRODUCTION", "reproduc")),
    "_unmet_obligations": (10309, (
        "PLAN STEPS THIS RUN OFFERED AND NEVER CALLED:",)),
    "_invented_formula": (10166, (
        "REFUSED. Do these next, in order:",)),
    "_nothing_matched_a_rules_table": (10003, (
        "REFUSED. You are answering that nothing matches, and the file",)),
    "_selected_from_a_rules_table": (10116, (
        "REFUSED. You are listing the rows that apply, and you selected",)),
    "_answer_contradicts_objective_ranking": (8373, (
        "REFUSED. The objective asks for the",)),
    "_invented_model_family": (8445, (
        "REFUSED. The answer names a model family that no tool reported running:",)),
    "_answer_quotes_a_superseded_figure": (9543, (
        "REFUSED. Your answer quotes a figure your own run superseded.",)),
    "_mislabelled_option": (8301, (
        "REFUSED. The answer pairs an option letter with a value the",)),
    "_reported_as_confirmed": (11340, (
        "This answer reports an EXPLORATORY result as a confirmed prediction.",)),
    "_rate_choice_refusal": (8593, (
        "NOT FINISHED — an ambiguity this run measured has been resolved without",)),
    "_reading_choice_refusal": (8296, (
        "REFUSED. Your answer rests on a filter choice nothing has settled.",)),
    "_gate_refusal": (10572, (
        "FINISH REFUSED by the evidence gate (the harness, not you).",)),
}


def from_state() -> dict:
    """What the LIVE store knows. Exact, and all it keeps."""
    import sqlite3

    conn = sqlite3.connect("file:" + traces.LIVE_DB.as_posix() + "?mode=ro", uri=True)
    agg = collections.Counter()
    n = 0
    for (rid, st) in conn.execute("SELECT id, state FROM runs"):
        try:
            s = json.loads(st or "{}")
        except Exception:
            continue
        if "finish_bounced" not in s:       # not an agent run
            continue
        n += 1
        for k in ("gate_refusals", "rate_refusals", "reading_refusals"):
            if s.get(k):
                agg[k + " > 0"] += 1
        for k in ("finish_bounced", "abstention_bounced"):
            if s.get(k):
                agg[k] += 1
        for k in ("sensitivity_clashes", "rate_clashes", "refused_finish"):
            if s.get(k):
                agg[k + " non-empty"] += 1
    conn.close()
    return {"agentRuns": n, "counters": dict(agg)}


def from_artifacts() -> dict:
    """Attribute every refusal TEXT in a committed trace to the check that wrote
    it. Only the artifacts carry the text; the store does not."""
    fired = collections.Counter()
    where: dict[str, list[str]] = {}
    refusals = 0
    steps = 0
    for r in traces.json_runs():
        for s in r["steps"]:
            steps += 1
            obs = s.get("observation") or ""
            if s.get("errorClass") != "RefusedBeforeExecution":
                continue
            refusals += 1
            for name, (_line, sigs) in SIGNATURES.items():
                if any(sig in obs for sig in sigs):
                    fired[name] += 1
                    where.setdefault(name, []).append(f"{r['run_id']}#{s.get('index')}")
    return {"artifacts": len(traces.json_runs()), "steps": steps,
            "refusedSteps": refusals, "fired": dict(fired), "where": where}


def certifiable() -> dict:
    """The agent-route equivalent of the chat route's 22-of-22."""
    rows = []
    for r in traces.json_runs():
        g = (r["state"] or {}).get("gate")
        if not isinstance(g, dict):
            continue
        rows.append({
            "run": r["run_id"], "stopped": r["stopped"],
            "certifiable": g.get("certifiable"), "safe": g.get("safe"),
            "claims": g.get("claims_checked"), "blocking": g.get("blocking_count"),
        })
    band = collections.Counter()
    for x in rows:
        c = x["claims"]
        b = ("no gate" if c is None else "0 claims (vacuous)"
             if c == 0 else "1-10 claims" if c <= 10 else ">10 claims")
        band[(b, bool(x["certifiable"]))] += 1
    return {
        "runsWithGate": len(rows),
        "certifiableTrue": sum(1 for x in rows if x["certifiable"]),
        "safeTrue": sum(1 for x in rows if x["safe"]),
        "byClaimBand": {f"{k[0]} / certifiable={k[1]}": v
                        for k, v in sorted(band.items())},
        "rows": rows,
    }


def certifiable_chat() -> dict:
    """The same question on the CHAT route, from `gate_results` in the live
    store -- 134 rows, all of them in projects whose runs are `chat-*` (72) or
    `run-*` (4). FIELD_05 measured 22 turns; this is every row the store has."""
    import sqlite3

    conn = sqlite3.connect("file:" + traces.LIVE_DB.as_posix() + "?mode=ro", uri=True)
    band = collections.Counter()
    n = cert = 0
    for (payload,) in conn.execute("SELECT payload FROM gate_results"):
        g = json.loads(payload or "{}")
        n += 1
        cert += bool(g.get("certifiable"))
        c = g.get("claims_checked") or 0
        b = "0 claims (vacuous)" if c == 0 else "1-10 claims" if c <= 10 else ">10 claims"
        band[f"{b} / certifiable={bool(g.get('certifiable'))}"] += 1
    conn.close()
    return {"rows": n, "certifiableTrue": cert, "byClaimBand": dict(band)}


def main() -> None:
    report = {"state": from_state(), "artifacts": from_artifacts(),
              "certifiable": certifiable(), "certifiableChat": certifiable_chat()}
    print("LIVE STORE (the only counters it keeps)")
    print(json.dumps(report["state"], indent=1))
    print()
    a = report["artifacts"]
    print(f"COMMITTED ARTIFACTS  {a['artifacts']} runs / {a['steps']} steps / "
          f"{a['refusedSteps']} refused turns")
    for name, (line, _s) in SIGNATURES.items():
        n = a["fired"].get(name, 0)
        mark = " " if n else "  NEVER"
        print(f"  {name:<40} L{line:<6} {n:>3}{mark}")
    print()
    print("CERTIFIABLE, agent route")
    c = report["certifiable"]
    print(f"  {c['certifiableTrue']} of {c['runsWithGate']} runs certifiable; "
          f"{c['safeTrue']} safe")
    for k, v in c["byClaimBand"].items():
        print(f"    {k:<40} {v}")
    cc = report["certifiableChat"]
    print(f"CERTIFIABLE, chat route: {cc['certifiableTrue']} of {cc['rows']} gate rows")
    for k, v in sorted(cc["byClaimBand"].items()):
        print(f"    {k:<40} {v}")
    out = pathlib.Path(__file__).with_name("p_b_refusals.json")
    out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print("\nwrote", out)


if __name__ == "__main__":
    main()
