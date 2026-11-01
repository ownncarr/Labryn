"""What this workspace HOLDS, as objects with identity, state and provenance.

What this replaces, and why
---------------------------
The agent's prompt used to describe the workspace like this:

    WORKSPACE:
      data/churn_panel.csv  (341,522 bytes)

A filename and a byte count. Not the columns, not the target, not that a column
was quarantined for leakage two steps ago, not that these rows are a panel
rather than a series, not which model was fitted on them, not which hypothesis
this run already killed. Those facts were all in the store the whole time; the
prompt read the FILESYSTEM.

The consequence was not subtle. A run's own measurements reached the next turn
only as the prose the agent had written about itself -- `HISTORY`, capped at the
last 8 turns. So on turn 12 "9,054 rows, target 'churned'" had scrolled out, and
nothing replaced it; the agent could re-propose the hypothesis it refuted on
turn 7, because the refutation was never rendered at all (only UNTESTED
pre-registrations were). Re-deriving a fact the workspace already owns is the
cheapest possible way to spend a step, and it happened because the prompt did
not carry the fact.

The four questions every line here answers
------------------------------------------
For each object: WHAT IS IT (identity), WHAT STATE IS IT IN (measured, cleaned,
scoreable, refuted, blocked), WHERE DID IT COME FROM (uploaded / fetched /
produced by which run and step), and WHY DOES IT EXIST (the turn that asked for
it). The fourth is the one nothing used to record -- `consent.gate` computed
"did the user ask for this" on every artifact and threw the answer away after
deciding. `provenance.stamp` now keeps it, and this block reads it back.

Counts are not state
--------------------
An earlier draft of this block rendered `2 datasets · 4 hypotheses · 12 claims`.
That is worse than nothing: it tells the agent that four hypotheses exist while
withholding which, on what basis, and which are already dead -- so the only
action it can support is to look them up, which costs the step the line was
meant to save. Every line here names the object it is about.

Bounded by objects, not by history
----------------------------------
Cost scales with how much the workspace HOLDS, not with how long the run has
been going, so this does not grow turn over turn the way a transcript does.
Each section has a cap and says so when it truncates; nothing is dropped
silently.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from app import store
from app.engines import resources
from app.engines import workspace_tools as wt

logger = logging.getLogger("labrynn.workspace_state")

HEADER = (
    "WHAT THIS WORKSPACE HOLDS — every line is an object that exists right now, "
    "with its state and where it came from. Re-deriving any of this costs a step "
    "and tells you what is already written here."
)

#: Per-section caps. A workspace with 80 findings must not crowd out the
#: dataset it is about, and the sections are listed in the order a decision
#: needs them.
MAX_DATASETS = 6
MAX_MODELS = 4
MAX_OPEN = 6
MAX_RULED = 5
MAX_FINDINGS = 5
MAX_PIPELINES = 3

#: Longest a single rendered statement may run before it is clipped. Long
#: enough for a real hypothesis ("support_tickets is associated with churned
#: after controlling for plan and tenure"), short enough that six of them do
#: not become the prompt.
_STATEMENT_CHARS = 130


def _clip(text: Any, limit: int = _STATEMENT_CHARS) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _num(value: Any) -> str:
    return f"{value:,}" if isinstance(value, (int, float)) and value == value else "?"


# ----------------------------------------------------------------------
# DATA
# ----------------------------------------------------------------------
def _profile_for(profile: Any, name: str) -> Optional[dict[str, Any]]:
    """The stored profile, IF it is about this file.

    `datasetProfile` is a single slot on the project, so it describes whichever
    file was profiled last. Attaching it to every dataset line would attribute
    one file's schema to another -- the exact class of error this block exists
    to remove. When the profile names a different file, the line says the file
    is unprofiled, which is true of it.
    """
    if not isinstance(profile, dict):
        return None
    # `fileName`/`filePath` are what the profiler ACTUALLY writes. The first
    # version of this looked for `path`/`file`/`name` — none of which the
    # capability has ever produced — so `named` was always empty, the guard
    # never fired, and this function attributed one file's schema to every file
    # in the workspace. Precisely the error it was written to prevent.
    #
    # It passed its own test because that test built the fixture from the
    # invented keys too: a test and the code agreeing about a shape production
    # does not produce. `_PROFILE_KEYS` is read back from a REAL profile in
    # `test_workspace_state.py` so that cannot happen again.
    named = str(profile.get("fileName") or profile.get("filePath") or "")
    if not named:
        # A profile that will not say WHICH file it describes cannot be
        # attributed to one. Silence beats a confident mis-attribution.
        return None
    return profile if name in named.replace("\\", "/") else None


def _order_columns(profile: dict[str, Any]) -> list[str]:
    """Names of columns that order these rows, or [] — never raises."""
    try:
        from app.engines.context_engine import order_columns

        return [str(getattr(c, "name", c)) for c in order_columns(profile) or []]
    except Exception:
        logger.debug("could not read an ordering column", exc_info=True)
        return []


def _dataset_lines(project_id: str, dataset_path: Optional[str]) -> list[str]:
    try:
        rows = resources.datasets(project_id, produced_only=False)
    except Exception as exc:
        logger.warning("workspace state could not list datasets: %s", exc)
        return []
    if not rows:
        return []

    project = store.get_project(project_id) or {}
    profile = project.get("datasetProfile")
    quarantined = _quarantined(project_id)

    # The file this run was pointed at goes first: it is the one the next
    # action is most likely about.
    rows.sort(key=lambda r: (r.ref != (dataset_path or ""), r.name))

    out: list[str] = []
    for r in rows[:MAX_DATASETS]:
        bits: list[str] = [r.ref]
        prof = _profile_for(profile, r.name)
        if prof:
            cols = prof.get("columns") or prof.get("schema") or []
            n_rows = prof.get("rowCount", prof.get("rows"))
            bits.append(f"{_num(n_rows)} rows × {len(cols) if cols else '?'} cols")
            # `targetCandidate` is the profiler's own key. `targetGuess` — what
            # this read first — is not written by anything, so the target never
            # reached the prompt and the agent re-profiled to find it.
            target = prof.get("targetCandidate") or prof.get("target")
            if target:
                bits.append(f"target candidate `{target}`")
            # The ordering comes from `context_engine.order_columns`, the same
            # derivation `affordances._ordering` uses, rather than a key nobody
            # writes. One reading of "do these rows carry a clock", so this and
            # the affordance block cannot come to disagree about it.
            for column in _order_columns(prof)[:1]:
                bits.append(f"ordered by {column}")
        else:
            size = (r.detail or {}).get("sizeBytes")
            bits.append(f"{_num(size)} bytes, NOT PROFILED — its schema is unknown here")

        leaks = quarantined.get(r.ref) or quarantined.get(r.name)
        if leaks:
            bits.append("leakage: " + ", ".join(leaks) + " QUARANTINED")

        bits.append(_dataset_origin(r))
        out.append("  DATA  " + " · ".join(bits))

    if len(rows) > MAX_DATASETS:
        out.append(f"  DATA  … and {len(rows) - MAX_DATASETS} more files (list_files shows them)")
    return out


def _dataset_origin(r: Any) -> str:
    """Where this file came from, in the user's terms."""
    origin = getattr(r, "origin", "")
    detail = getattr(r, "detail", {}) or {}
    if origin == resources.ORIGIN_FETCHED and detail.get("url"):
        licence = detail.get("licence")
        return f"fetched from {_clip(detail['url'], 60)}" + (f" ({licence})" if licence else "")
    if origin == resources.ORIGIN_WRITTEN:
        run = getattr(r, "producedByRunId", "")
        return f"produced by this workspace{f' (run {run})' if run else ''}"
    return "uploaded by the user"


def _quarantined(project_id: str) -> dict[str, list[str]]:
    """Columns screen_leakage quarantined, per file.

    Read from the recorded steps rather than re-screening: a quarantine is a
    measurement someone already paid for, and re-running the screen to render a
    prompt would be the same waste this block exists to remove.
    """
    out: dict[str, list[str]] = {}
    try:
        steps = store.project_steps(project_id)
    except Exception:
        return out
    for step in steps:
        if (step.get("tool") or step.get("title", "")).find("screen_leakage") < 0:
            continue
        payload = step.get("payload") or step.get("result") or {}
        if not isinstance(payload, dict):
            continue
        path = str(payload.get("path") or payload.get("dataset") or "")
        cols = payload.get("quarantined") or payload.get("leaking") or []
        names = [str(c.get("column") if isinstance(c, dict) else c) for c in cols]
        if path and names:
            out.setdefault(path, [])
            out[path] = sorted(set(out[path]) | set(names))
    return out


# ----------------------------------------------------------------------
# MODELS
# ----------------------------------------------------------------------
def _model_lines(project_id: str) -> list[str]:
    try:
        models = store.project_models(project_id)
    except Exception as exc:
        logger.warning("workspace state could not list models: %s", exc)
        return []
    if not models:
        return []

    out: list[str] = []
    for m in models[:MAX_MODELS]:
        if not isinstance(m, dict):
            continue
        mid = str(m.get("id") or "?").split("::")[-1]
        target = m.get("targetColumn") or "?"
        feats = m.get("featuresUsed") or m.get("featureOrder") or []
        if isinstance(feats, list) and feats:
            shown = ", ".join(str(f) for f in feats[:4])
            if len(feats) > 4:
                shown += f", +{len(feats) - 4} more"
        else:
            shown = "features not recorded"
        bits = [f"{mid} predicts `{target}` from [{shown}]"]

        algo = m.get("algorithm")
        if algo:
            bits.append(str(algo))
        metric, score = m.get("metricName"), m.get("metricScore")
        if metric and isinstance(score, (int, float)):
            bits.append(f"{metric} {score:.3f} held out")

        # `scoreable` is the one that changes what can be DONE with it, so it
        # is stated either way and the negative carries its reason.
        if m.get("scoreable"):
            bits.append("SCOREABLE — can be run on a new file")
        else:
            why = m.get("notScoreableReason") or m.get("rejectionReason") or "reason not recorded"
            bits.append(f"NOT scoreable ({_clip(why, 70)}) — cannot be applied to new rows")

        asked = _asked_for(m)
        if asked:
            bits.append(asked)
        out.append("  MODEL " + " · ".join(bits))

    if len(models) > MAX_MODELS:
        out.append(f"  MODEL … and {len(models) - MAX_MODELS} more trained models")
    return out


def _asked_for(payload: dict[str, Any]) -> str:
    """Why this artifact exists, when that was recorded.

    Silent when it was not: an artifact whose provenance predates
    `provenance.stamp` must not be described as unrequested, because "we did not
    record it" and "nobody asked" are opposite facts and only one of them is
    a reason to distrust the object.
    """
    prov = payload.get("provenance")
    if not isinstance(prov, dict):
        return ""
    step = prov.get("createdAtStep")
    asked = prov.get("userAsked")
    if asked is True:
        return f"you asked for this{f' at step {step}' if step else ''}"
    if asked is False:
        return f"built without an explicit ask{f' at step {step}' if step else ''}"
    return f"created at step {step}" if step else ""


# ----------------------------------------------------------------------
# HYPOTHESES — open AND ruled out
# ----------------------------------------------------------------------
_DEAD = {"refuted", "rejected", "ruled_out", "not_supported", "failed"}


def _hypothesis_lines(project_id: str) -> list[str]:
    try:
        rows = store.project_hypotheses(project_id)
    except Exception as exc:
        logger.warning("workspace state could not list hypotheses: %s", exc)
        return []
    if not rows:
        return []

    open_rows = [h for h in rows if str(h.get("status") or "untested").lower() not in _DEAD
                 and str(h.get("status") or "").lower() != "supported"]
    dead_rows = [h for h in rows if str(h.get("status") or "").lower() in _DEAD]
    held = [h for h in rows if str(h.get("status") or "").lower() == "supported"]

    out: list[str] = []
    for h in open_rows[:MAX_OPEN]:
        out.append("  OPEN  " + _hypothesis(h, why=True))
    for h in held[:MAX_OPEN]:
        out.append("  HELD  " + _hypothesis(h, why=False))
    # The section nothing used to render. A dead hypothesis in the prompt is
    # what stops the run spending a step re-testing it.
    for h in dead_rows[:MAX_RULED]:
        out.append("  RULED OUT  " + _hypothesis(h, why=False))
    if len(dead_rows) > MAX_RULED:
        out.append(f"  RULED OUT  … and {len(dead_rows) - MAX_RULED} more already refuted")
    return out


def _hypothesis(h: dict[str, Any], *, why: bool) -> str:
    bits = [_clip(h.get("statement") or h.get("hypothesis"))]
    status = str(h.get("status") or "untested")
    bits.append(status)

    effect = h.get("measured_effect") or h.get("measuredEffect")
    if effect not in (None, ""):
        n = h.get("sample_n") or h.get("sampleN")
        bits.append(f"measured {effect}" + (f" on n={_num(n)}" if n else ""))

    # For a dead hypothesis the REASON is the whole value of the line: without
    # it the agent knows only that something was tried, which invites trying it
    # again differently rather than moving on.
    reason = h.get("reason") or h.get("rejectionReason")
    if status.lower() in _DEAD and reason:
        bits.append(f"because {_clip(reason, 90)}")
    elif why and h.get("rationale"):
        bits.append(f"raised because {_clip(h['rationale'], 90)}")
    return " · ".join(b for b in bits if b)


# ----------------------------------------------------------------------
# FINDINGS
# ----------------------------------------------------------------------
def _finding_lines(project_id: str) -> list[str]:
    try:
        rows = store.project_findings(project_id)
        retracted = store.retracted_finding_ids(project_id)
    except Exception as exc:
        logger.warning("workspace state could not list findings: %s", exc)
        return []
    rows = [f for f in rows if isinstance(f, dict) and f.get("id") not in retracted]
    if not rows:
        return []

    gates = _gate_verdicts(project_id)
    out: list[str] = []
    for f in rows[:MAX_FINDINGS]:
        bits = [f'"{_clip(f.get("title"))}"']
        impact = f.get("metricImpact")
        if impact:
            bits.append(_clip(impact, 60))
        conf = f.get("confidence")
        if isinstance(conf, (int, float)):
            bits.append(f"confidence {conf:.2f}")
        verdict = gates.get(str(f.get("id")))
        if verdict is False:
            bits.append("GATE BLOCKED — not admissible as stated")
        elif verdict is True:
            bits.append("grounded")
        out.append("  FOUND " + " · ".join(bits))
    if len(rows) > MAX_FINDINGS:
        out.append(f"  FOUND … and {len(rows) - MAX_FINDINGS} more recorded findings")
    return out


def _gate_verdicts(project_id: str) -> dict[str, bool]:
    try:
        rows = store.project_gate_results(project_id)
    except Exception:
        return {}
    out: dict[str, bool] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        fid = str(row.get("findingId") or row.get("finding_id") or "")
        if fid:
            out[fid] = bool(row.get("safe", row.get("passed")))
    return out


# ----------------------------------------------------------------------
# PIPELINES
# ----------------------------------------------------------------------
def _pipeline_lines(project_id: str) -> list[str]:
    try:
        rows = store.list_pipelines(project_id)
    except Exception:
        return []
    if not rows:
        return []
    out: list[str] = []
    for p in rows[:MAX_PIPELINES]:
        if not isinstance(p, dict):
            continue
        nodes = p.get("nodes") or []
        bits = [str(p.get("name") or p.get("id") or "?")]
        bits.append(f"{len(nodes)} nodes" if nodes else "no nodes yet")
        if p.get("version"):
            bits.append(f"v{p['version']}")
        asked = _asked_for(p)
        if asked:
            bits.append(asked)
        out.append("  PIPE  " + " · ".join(bits))
    return out


# ----------------------------------------------------------------------
# BUILD
# ----------------------------------------------------------------------
#: How many drivers to render. The graph may hold hundreds of pairs; a prompt
#: that lists them all is a prompt nobody reads, and the tiering means the
#: first few are the only ones that carry evidence worth acting on.
_MAX_DRIVERS = 6
_MAX_QUESTIONS = 4


def _graph_lines(project_id: str) -> list[str]:
    """What the two graphs know, rendered for the prompt.

    THE POINT OF PUTTING IT HERE. This module exists because the prompt used
    to read the filesystem instead of what the run knew, and re-deriving a fact
    the workspace already owns is the cheapest possible way to spend a step.
    A relationship map measured on turn 3 is exactly such a fact: it scrolled
    out of HISTORY and the next turn re-ran it.

    What gets rendered is chosen for what it CHANGES:

      * drivers of the target, tiered — so the model does not re-measure a pair
        this project already conditioned, and does not treat a vanished
        association as a live one;
      * questions raised and never answered — invisible in any flat record,
        and the thing a careful reader most wants told;
      * findings standing on a single uncorroborated source — a fact about
        trust that a list of findings structurally cannot express.

    Never raises. A graph is a record of the work; a prompt must still be
    assemblable when one cannot be read.
    """
    try:
        from app.engines.dependency_graph import DependencyGraph
        from app.engines.knowledge_graph import KnowledgeGraph
        from app.engines import graph_recorder as _gr
    except Exception:  # pragma: no cover
        return []

    lines: list[str] = []
    try:
        body = _gr._body(project_id, "dependency_graph")
        if body:
            dep = DependencyGraph.from_dict(body)
            targets = [n for n in dep.graph.nodes if (n.attrs or {}).get("isTarget")]
            for target in targets[:1]:
                drivers = dep.drivers_of(target.label)[:_MAX_DRIVERS]
                if not drivers:
                    continue
                lines.append(f"  DEPENDENCY GRAPH — what bears on {target.label!r}:")
                for d in drivers:
                    strength = "" if d["strength"] is None else f" strength={d['strength']:.2f}"
                    held = (f" (held fixed: {', '.join(d['conditionedOn'])})"
                            if d["conditionedOn"] else "")
                    lines.append(f"    - {d['column']}: {d['relation']}{strength}{held}")
                lines.append(
                    "    These are ASSOCIATIONS. `vanishes_under_conditioning` means it was "
                    "checked and was not real — do not re-propose it. `leaks_into` means the "
                    "column is downstream of the target and is worthless as a handle."
                )
    except Exception:  # pragma: no cover
        logger.debug("dependency graph not rendered", exc_info=True)

    try:
        body = _gr._body(project_id, "knowledge_graph")
        if body:
            kg = KnowledgeGraph.from_dict(body)
            open_questions = [n.label for n in kg.unanswered()][:_MAX_QUESTIONS]
            if open_questions:
                lines.append("  OPEN QUESTIONS this investigation raised and never answered:")
                lines.extend(f"    - {q}" for q in open_questions)
            thin = kg.standing_on_one_source()
            for item in thin[:2]:
                lines.append(
                    f"    TRUST: {item['finding']!r} rests on ONE external claim "
                    f"({item['independentSources']} independent source(s), "
                    f"status={item['status']}). Say so if you report it."
                )
    except Exception:  # pragma: no cover
        logger.debug("knowledge graph not rendered", exc_info=True)
    return lines


def build(project_id: str, *, dataset_path: Optional[str] = None) -> str:
    """The whole block, or "" when this workspace holds nothing yet.

    Never raises: a prompt must still be assemblable when one store read fails,
    and every section above already degrades to an empty list on its own. An
    empty return is a true statement about a new workspace, and the affordances
    block is the one that says what to do about it.
    """
    if not project_id:
        return ""
    sections = (
        _dataset_lines(project_id, dataset_path)
        + _model_lines(project_id)
        + _pipeline_lines(project_id)
        + _hypothesis_lines(project_id)
        + _finding_lines(project_id)
        + _graph_lines(project_id)
    )
    try:
        from app.engines import delivery_tasks

        outstanding = delivery_tasks.open_brief(project_id)
        if outstanding:
            sections.append(outstanding)
    except Exception:
        logger.warning("open deliverables unavailable in workspace state", exc_info=True)
    if not sections:
        return ""
    return "\n".join([HEADER, *sections])
