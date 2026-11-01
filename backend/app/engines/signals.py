"""Standing pipelines — a pipeline that keeps a piece of knowledge current.

A pipeline was "replay these steps on new data". A SIGNAL is the other half:
a named, versioned value that a clock keeps up to date, that carries its own
freshness and its own uncertainty, and that other software reads over HTTP.

Three facts this module exists to keep apart, because collapsing any of them is
the defect class this product is organised against:

1. **`stale` vs `failing`.** "Nobody asked for a fresh one" and "we asked and
   could not get one" are different facts a user acts on differently. `extract.py`
   already got this right once for `blank` vs `unread`; this is the same rule.
2. **`computedAt` vs `lastAttemptAt`.** `computed_at` lives on the VALUE row and
   is written only when a refresh succeeds, so a signal that has not computed in
   three days cannot report "updated 4 minutes ago" — there is no code path that
   could advance it on a failure, because the failure path never inserts a row.
3. **A stored freshness flag would BE the bug.** Nothing here persists
   `state`. The facts are stored (`computed_at`, `stale_after_sec`, the refresh
   columns, the edges) and every state is derived on read, per the doctrine
   `run_ledger.py:1-14` states for tasks.

Confidence has exactly three permitted bases (`agreement`, `interval`,
`not_computed`) and `null` is a first-class answer. `investigation.py`'s
`1 - p` is deliberately NOT reused: it is not a probability of anything and it
cannot tell n=8 from n=80,000.

What this is NOT: a job queue, a DAG executor, a cron. Due-ness lives in a
column, one conditional UPDATE claims a refresh, and staleness is derived on
read rather than pushed. See `docs/research/gap-standing-pipelines.md` §E.
"""
from __future__ import annotations

import json
import logging
import math
import re
import statistics
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Optional

from app import store

logger = logging.getLogger("labrynn.signals")

#: Floor on a schedule. A signal refreshing every 60s over a pipeline that
#: trains a model saturates the box; this is cheaper than the incident.
MIN_INTERVAL_SEC = 300

#: How often the in-process clock looks for due signals.
TICK_SEC = 60

#: Backoff multiplier cap. A failing signal retries less often and is NEVER
#: auto-disabled: silently stopping is the same defect class as silently
#: serving stale, so it must keep visibly failing.
MAX_BACKOFF_MULTIPLE = 6

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$")

#: One refresh at a time, PROCESS-WIDE, and refused rather than queued.
#: `PipelineEngine.run` executes whatever generated Python the pipeline holds
#: and writes intermediates into the shared project workspace, so a refresh is
#: CPU and disk, not a lookup. `claimed_at` bounds it per SIGNAL and `tick()`
#: bounds the CLOCK; the unauthenticated HTTP path was bounded by nothing, and
#: 45 concurrent refreshes took `/health` from 15 ms to 19 s. FastAPI runs a
#: `def` endpoint in a bounded threadpool, so occupancy — not CPU — is what
#: starves the event loop. Refusing with 409 keeps that occupancy at one.
_REFRESH_SLOT = threading.BoundedSemaphore(1)

#: How long a claim may stand before another process may assume its owner died.
#: `reconcile_claims()` used to clear EVERY claim at boot on the premise that
#: nothing can be refreshing at process start — which is exactly what the
#: two-process story denies, and it demonstrably cleared a live claim.
#: ponytail: a lease, not a liveness check. `os.kill(pid, 0)` TERMINATES the
#: process on Windows, so PID probing is not available; a refresh that really
#: runs longer than the lease can still be reconciled out from under itself.
CLAIM_LEASE_SEC = 3600

#: Slack on a value stamped in the future. A host clock that moved backwards, or
#: a restored database, must not make a value indefinitely `current`.
CLOCK_SLACK_SEC = 60

#: Every state a signal can be in. `usable` is derived separately — a value can
#: be fresh enough to act on while its refresh is already failing.
STATES = (
    "never_computed", "not_a_number", "retracted", "input_lost", "input_retracted",
    "input_stale", "failing", "stale", "current",
)

#: Which loss wins when a signal has several damaged inputs. A lost workspace is
#: a more specific fact than a retraction, which is more specific than staleness.
_INPUT_RANK = {"input_stale": 1, "input_retracted": 2, "input_lost": 3}

#: Internal ids have no business on a read surface. `lastError` served
#: "PipelineError: No pipeline 'pl-deleted-by-someone'" on the external API.
#: Every id prefix this codebase mints that can reach a signal's error string —
#: enumerated, because a guard that handles one spelling is how each of the last
#: four cycles' fixes was defeated. Longest alternative first: `plrun-` before
#: `pl-`, or the shorter one wins and leaks the rest of the id.
_ID_RE = re.compile(r"\b(plrun|mrun|proj|step|sig|run|pl|sv)-[A-Za-z0-9_-]+")
_ID_NOUN = {"plrun": "run", "mrun": "run", "run": "run", "proj": "workspace",
            "step": "step", "sig": "signal", "pl": "pipeline", "sv": "value"}


class SignalError(ValueError):
    """A signal could not be declared or read as asked."""


class SignalBusy(RuntimeError):
    """A refresh is already in flight for this signal."""


# ---------------------------------------------------------------------------
# Time. Stored in SQLite's own 'YYYY-MM-DD HH:MM:SS' UTC form so that
# `next_due_at <= datetime('now')` is a correct comparison inside SQL.
# ---------------------------------------------------------------------------
def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)


def _sql(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _event_time() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")


def _parse(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    text = str(value).strip().replace("T", " ").replace("Z", "")
    try:
        parsed = datetime.fromisoformat(text)
        return parsed.astimezone(timezone.utc).replace(tzinfo=None) if parsed.tzinfo else parsed
    except ValueError:
        return None


def _iso(value: Optional[str]) -> Optional[str]:
    dt = _parse(value)
    return dt.isoformat(timespec="microseconds" if dt.microsecond else "seconds") + "Z" if dt else None


def _finite(value: Any) -> bool:
    """NaN and +-inf are not answers. They are the absence of one wearing a type.

    `_extract_output` guards that the answer is a NUMBER; a float can be a number
    and still be nothing. SQLite then stores NaN as NULL in `value_num`, so the
    row exists, `value_text` is never set, and every downstream read that derives
    "we have a value" from row existence publishes `usable: true, value: null`.
    """
    return not isinstance(value, float) or math.isfinite(value)


def _value_of(row: Any) -> Any:
    """The value a row actually carries, or None. Row EXISTENCE is not a value."""
    if row is None:
        return None
    return row["value_num"] if row["value_num"] is not None else row["value_text"]


def _scrub_error(text: Optional[str]) -> str:
    """Strip internal ids out of an error that will be served over `/v1`."""
    return _ID_RE.sub(lambda m: f"<{_ID_NOUN[m.group(1)]} id withheld>", text or "")


# ---------------------------------------------------------------------------
# Declaring a signal
# ---------------------------------------------------------------------------
def validate_output_spec(spec: Any) -> dict[str, Any]:
    """A pipeline that cannot state its answer as a NAMED KEY is not a signal.

    Refusing is the correct behaviour, in the same spirit as `PipelineStep.
    validate()` refusing a step it cannot re-point. The alternative — an
    expression language, or an LLM asked to "summarise the run into a value" —
    reintroduces the one failure this product exists to prevent: a number whose
    derivation cannot be stated.
    """
    if not isinstance(spec, dict):
        raise SignalError("outputSpec must be an object")
    if not isinstance(spec.get("step"), int) or spec["step"] < 0:
        raise SignalError("outputSpec.step must be the 0-based index of the step that computes the answer")
    key = spec.get("key")
    if not isinstance(key, str) or not key:
        raise SignalError("outputSpec.key must name the key holding the answer")
    kind = spec.get("kind", "number")
    if kind not in ("number", "text"):
        raise SignalError("outputSpec.kind must be 'number' or 'text'")
    out = {"step": int(spec["step"]), "key": key, "kind": kind}
    for optional in ("ci_key", "values_key", "evidence_count_key"):
        if spec.get(optional):
            out[optional] = str(spec[optional])
    if spec.get("tolerance") is not None:
        tol = float(spec["tolerance"])
        if not 0 < tol < 1:
            raise SignalError("outputSpec.tolerance must be a fraction between 0 and 1")
        out["tolerance"] = tol
    return out


def create_signal(
    project_id: str,
    *,
    slug: str,
    pipeline_id: str,
    output_spec: dict[str, Any],
    name: str = "",
    unit: str = "",
    dataset_path: Optional[str] = None,
    interval_sec: Optional[int] = None,
    stale_after_sec: int = 86400,
    inputs: Optional[Iterable[str]] = None,
) -> dict[str, Any]:
    slug = (slug or "").strip().lower()
    if not _SLUG_RE.match(slug):
        raise SignalError(
            "slug must be lowercase letters, digits and hyphens (3-64 chars) — it is the "
            "permanent external name other software addresses this signal by"
        )
    spec = validate_output_spec(output_spec)
    if interval_sec is not None:
        interval_sec = int(interval_sec)
        if interval_sec < MIN_INTERVAL_SEC:
            raise SignalError(
                f"intervalSec must be at least {MIN_INTERVAL_SEC}s; a shorter cadence over a "
                "pipeline that trains a model saturates this machine"
            )
    stale_after_sec = int(stale_after_sec)
    if stale_after_sec <= 0:
        raise SignalError("staleAfterSec must be positive: it is when this value stops being current")

    signal_id = f"sig-{uuid.uuid4().hex[:10]}"
    now = _now()
    due = _sql(now) if interval_sec else None
    with store.connect() as conn:
        if conn.execute("SELECT 1 FROM signals WHERE slug = ?", (slug,)).fetchone():
            raise SignalError(f"a signal named {slug!r} already exists")
        if not conn.execute(
            "SELECT 1 FROM pipelines WHERE pipeline_id = ? AND project_id = ?",
            (pipeline_id, project_id),
        ).fetchone():
            raise SignalError(f"no pipeline {pipeline_id!r} in this workspace")
        conn.execute(
            "INSERT INTO signals (id, slug, project_id, pipeline_id, name, unit, output_spec,"
            " dataset_path, interval_sec, stale_after_sec, next_due_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (signal_id, slug, project_id, pipeline_id, name or slug, unit,
             json.dumps(spec), dataset_path, interval_sec, stale_after_sec, due),
        )
        for upstream_slug in dict.fromkeys(inputs or ()):
            _add_edge(conn, signal_id, str(upstream_slug))
    return get_signal(slug)  # type: ignore[return-value]


def _add_edge(conn, downstream_id: str, upstream_slug: str) -> None:
    row = conn.execute("SELECT id FROM signals WHERE slug = ?", (upstream_slug,)).fetchone()
    if not row:
        raise SignalError(f"no signal {upstream_slug!r} to depend on")
    upstream_id = row["id"]
    if upstream_id == downstream_id or _reaches(conn, upstream_id, downstream_id):
        raise SignalError(
            f"{upstream_slug!r} already depends on this signal, directly or through another — "
            "a cycle would make every value in the loop derived from itself"
        )
    conn.execute(
        "INSERT OR REPLACE INTO signal_inputs (downstream_id, upstream_id, upstream_slug)"
        " VALUES (?, ?, ?)",
        (downstream_id, upstream_id, upstream_slug),
    )


def _reaches(conn, start_id: str, target_id: str) -> bool:
    """Is `target_id` upstream of `start_id`? Cycle check, at edge creation."""
    seen, stack = set(), [start_id]
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        for row in conn.execute(
            "SELECT upstream_id FROM signal_inputs WHERE downstream_id = ? AND upstream_id IS NOT NULL",
            (node,),
        ).fetchall():
            if row["upstream_id"] == target_id:
                return True
            stack.append(row["upstream_id"])
    return False


def update_signal(
    slug: str,
    *,
    enabled: Optional[bool] = None,
    interval_sec: Optional[int] = None,
    stale_after_sec: Optional[int] = None,
) -> dict[str, Any]:
    if interval_sec is not None and int(interval_sec) < MIN_INTERVAL_SEC:
        raise SignalError(f"intervalSec must be at least {MIN_INTERVAL_SEC}s")
    if stale_after_sec is not None and int(stale_after_sec) <= 0:
        raise SignalError("staleAfterSec must be positive")
    sets, params = [], []
    for column, value in (("enabled", None if enabled is None else int(enabled)),
                          ("interval_sec", interval_sec),
                          ("stale_after_sec", stale_after_sec)):
        if value is not None:
            sets.append(f"{column} = ?")
            params.append(value)
    if not sets:
        raise SignalError("nothing to change")
    if interval_sec is not None:
        # A new cadence takes effect now rather than after the old one elapses.
        sets.append("next_due_at = ?")
        params.append(_sql(_now()))
    params.append(slug)
    with store.connect() as conn:
        cur = conn.execute(f"UPDATE signals SET {', '.join(sets)} WHERE slug = ?", params)
        if not cur.rowcount:
            raise SignalError(f"no signal {slug!r}")
    return get_signal(slug)  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
def _signal_row(conn, slug: str):
    return conn.execute("SELECT * FROM signals WHERE slug = ?", (slug,)).fetchone()


def get_signal(slug: str) -> Optional[dict[str, Any]]:
    with store.connect() as conn:
        row = _signal_row(conn, slug)
        return _envelope(conn, row) if row else None


def list_signals(project_id: Optional[str] = None, problems_only: bool = False) -> list[dict[str, Any]]:
    with store.connect() as conn:
        if project_id:
            rows = conn.execute(
                "SELECT * FROM signals WHERE project_id = ? ORDER BY created_at DESC",
                (project_id,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM signals ORDER BY created_at DESC").fetchall()
        out = [_envelope(conn, r) for r in rows]
    return [s for s in out if s["state"] != "current"] if problems_only else out


def history(slug: str, limit: int = 50) -> list[dict[str, Any]]:
    with store.connect() as conn:
        row = _signal_row(conn, slug)
        if not row:
            raise SignalError(f"no signal {slug!r}")
        values = conn.execute(
            "SELECT * FROM signal_values WHERE signal_id = ? ORDER BY version DESC LIMIT ?",
            (row["id"], int(limit)),
        ).fetchall()
    return [
        {
            "version": v["version"],
            "value": v["value_num"] if v["value_num"] is not None else v["value_text"],
            "confidence": v["confidence"],
            "confidenceBasis": v["confidence_basis"],
            "evidenceCount": v["evidence_count"],
            "computedAt": _iso(v["computed_at"]),
            "producedByRun": v["pipeline_run_id"],
            "retractedAt": _iso(v["retracted_at"]),
            "retractionReason": v["retraction_reason"],
        }
        for v in values
    ]


def lineage(slug: str) -> dict[str, Any]:
    """Transitive inputs, each carrying its own state. Lineage with health."""
    with store.connect() as conn:
        row = _signal_row(conn, slug)
        if not row:
            raise SignalError(f"no signal {slug!r}")
        seen: set[str] = set()
        nodes: list[dict[str, Any]] = []

        def walk(signal_id: str, depth: int) -> None:
            for edge in conn.execute(
                "SELECT * FROM signal_inputs WHERE downstream_id = ? ORDER BY upstream_slug",
                (signal_id,),
            ).fetchall():
                key = f"{signal_id}->{edge['upstream_slug']}"
                if key in seen:
                    continue
                seen.add(key)
                up = conn.execute(
                    "SELECT * FROM signals WHERE id = ?", (edge["upstream_id"],)
                ).fetchone() if edge["upstream_id"] else None
                nodes.append({
                    "slug": edge["upstream_slug"],
                    "depth": depth,
                    "dependentOf": signal_id,
                    "exists": bool(up),
                    "state": _state(conn, up, set())[0] if up else "lost",
                    "note": None if up else (
                        f"the workspace holding {edge['upstream_slug']!r} was deleted; "
                        "the edge survives so this loss can be named"
                    ),
                })
                if up:
                    walk(up["id"], depth + 1)

        walk(row["id"], 1)
    return {"slug": slug, "inputs": nodes}


def _latest_value(conn, signal_id: str):
    return conn.execute(
        "SELECT * FROM signal_values WHERE signal_id = ? ORDER BY version DESC LIMIT 1",
        (signal_id,),
    ).fetchone()


def _state(conn, row, visiting: set[str]) -> tuple[str, Optional[str], list[dict[str, Any]]]:
    """Derive (state, staleReason, inputs) for one signal. NEVER stored.

    Order matters and is the honesty contract:
      no value > retracted > input lost > input moved/unhealthy > failing > stale
    `failing` outranks `stale` because it is the more specific fact — "we asked
    and could not get one" is what the user acts on.
    """
    signal_id = row["id"]
    value = _latest_value(conn, signal_id)
    inputs: list[dict[str, Any]] = []
    consumed: dict[Any, Any] = {}
    if value is not None:
        evidence = json.loads(value["evidence"] or "{}")
        consumed = {i.get("slug"): i.get("version") for i in (evidence.get("inputs") or [])}

    # Cycles are refused at edge-creation time; this is belt and braces so a
    # hand-edited database cannot hang a read.
    guard = visiting | {signal_id}
    worst: Optional[str] = None
    reason: Optional[str] = None

    def worse(candidate: str, text: str) -> None:
        """Keep the MOST specific loss. Two damaged inputs used to report the
        first one alphabetically and silently switch to the second one later."""
        nonlocal worst, reason
        if _INPUT_RANK[candidate] > _INPUT_RANK.get(worst or "", 0):
            worst, reason = candidate, text

    declared: set[str] = set()
    for edge in conn.execute(
        "SELECT * FROM signal_inputs WHERE downstream_id = ? ORDER BY upstream_slug", (signal_id,)
    ).fetchall():
        slug = edge["upstream_slug"]
        declared.add(slug)
        up = conn.execute("SELECT * FROM signals WHERE id = ?", (edge["upstream_id"],)).fetchone() \
            if edge["upstream_id"] else None
        if up is None:
            when = _iso(edge["upstream_lost_at"])
            inputs.append({"slug": slug, "version": consumed.get(slug), "state": "lost",
                           "exists": False,
                           "note": "the workspace that produced it was deleted"
                                   + (f" on {when}" if when else "")})
            worse("input_lost", (
                f"Input signal '{slug}' no longer exists — the workspace that produced it was "
                + (f"deleted on {when}. " if when else "deleted. ")
                + _recompute_clause(value, edge["upstream_lost_at"])
            ))
            continue
        if up["id"] in guard:
            # NOT "current": a node this read refuses to re-enter is a node whose
            # state this read does not know, and saying `current` fabricates one.
            inputs.append({"slug": slug, "version": consumed.get(slug), "state": "unknown",
                           "exists": True, "note": "cycle guard: not re-entered on this read"})
            continue
        up_state, _up_reason, _ = _state(conn, up, guard)
        up_value = _latest_value(conn, up["id"])
        up_version = up_value["version"] if up_value else None
        note = None
        if up_state == "retracted" and up_value is not None:
            note = f"retracted {(_iso(up_value['retracted_at']) or '')}: {up_value['retraction_reason'] or 'no reason recorded'}"
        inputs.append({"slug": slug, "version": up_version, "state": up_state,
                       "exists": True, "note": note})
        if up_state == "retracted":
            worse("input_retracted", (
                f"Input signal '{slug}' v{up_version} was retracted"
                + (f" on {_iso(up_value['retracted_at'])}" if up_value is not None else "")
                + f": {(up_value['retraction_reason'] if up_value is not None else None) or 'no reason recorded'}. "
                + _recompute_clause(value, up_value["retracted_at"] if up_value is not None else None)
            ))
        elif up_state != "current":
            worse("input_stale",
                  f"Input signal '{slug}' is {up_state}, so this value rests on something that is not current.")
        elif up_version is not None and consumed.get(slug) is not None and up_version > consumed[slug]:
            worse("input_stale", (
                f"Computed from '{slug}' v{consumed[slug]} while v{up_version} exists; "
                "this value has not been recomputed against the newer input."
            ))

    # An input that was dropped (`remove_input`) after this value was computed.
    # Dropping the edge must not launder the value that was computed under it.
    for gone in sorted(s for s in consumed if s and s not in declared):
        inputs.append({"slug": gone, "version": consumed[gone], "state": "removed", "exists": False,
                       "note": "no longer a declared input; this value was computed while it was"})
        worse("input_stale", (
            f"Computed from '{gone}', which is no longer a declared input of this signal; "
            "it has not been recomputed since that input was dropped."
        ))

    nonfinite = row["last_outcome"] == "not_a_number"
    if _value_of(value) is None:
        if nonfinite:
            return "not_a_number", (
                "The last refresh ran to completion and its declared answer was not a finite "
                "number (NaN or infinity), so nothing was published. This is not a small value "
                "and it is not zero: there is no value."
            ), inputs
        return "never_computed", "This signal has never successfully computed a value.", inputs
    if value["retracted_at"]:
        return "retracted", (
            f"Retracted {_iso(value['retracted_at'])}: {value['retraction_reason'] or 'no reason recorded'}. "
            "No value is served."
        ), inputs
    if worst:
        return worst, reason, inputs

    failures = int(row["consecutive_failures"] or 0)
    if failures > 0:
        if nonfinite:
            return "not_a_number", (
                "The last refresh ran to completion and its declared answer was not a finite "
                "number (NaN or infinity); the value below is the last one that actually computed."
            ), inputs
        return "failing", (
            f"{failures} consecutive refresh attempt(s) have failed; the value below is the last "
            "one that actually computed."
        ), inputs
    age = _age_sec(value["computed_at"])
    if age is not None and age < -CLOCK_SLACK_SEC:
        return "stale", (
            f"This value is stamped {_iso(value['computed_at'])}, which is in the future — a host "
            "clock moved or this database was restored. It cannot be read as current."
        ), inputs
    if age is not None and age > int(row["stale_after_sec"]):
        return "stale", (
            "No refresh has been attempted recently enough; this value is older than its "
            "declared shelf life. Nothing has failed — nothing has run."
        ), inputs
    return "current", None, inputs


def _recompute_clause(value, since: Optional[str]) -> str:
    """Whether this value predates the loss, or was recomputed after it.

    "This value was computed from it and has not been recomputed" was
    UNCONDITIONAL text, and provably false: a downstream that recomputed three
    times after losing its upstream's workspace still served that sentence.
    """
    computed = _parse(value["computed_at"]) if value is not None else None
    lost = _parse(since)
    if computed and lost and computed > lost:
        return (
            f"This value was recomputed on {_iso(value['computed_at'])}, after that, but the input "
            "is still missing from this signal's declared lineage."
        )
    return "This value was computed from it and has not been recomputed."


def _age_sec(computed_at: Optional[str]) -> Optional[int]:
    """Signed, deliberately. Clamping at 0 made a value stamped in the future
    report `ageSec: 0` and stay `current` for as long as the skew lasted."""
    dt = _parse(computed_at)
    return None if dt is None else int((_now() - dt).total_seconds())


def _envelope(conn, row) -> dict[str, Any]:
    """The one shape a signal is ever served in.

    There is no read in which a consumer receives the value without also
    receiving its state. That is the whole design.
    """
    state, reason, inputs = _state(conn, row, set())
    value_row = _latest_value(conn, row["id"])
    # A row is not a value. A NaN answer is stored as NULL `value_num` with no
    # `value_text`, so deriving "we have a value" from row existence published
    # `state: current, usable: true, value: null` — the product's own worst case.
    serve = _value_of(value_row) is not None and state != "retracted"
    evidence = json.loads(value_row["evidence"] or "{}") if value_row is not None else {}
    failures = int(row["consecutive_failures"] or 0)
    age = _age_sec(value_row["computed_at"]) if serve else None
    retraction = _last_retraction(conn, row["id"])
    # `usable` is about the VALUE, `state` is the most specific fact about the
    # situation: a signal whose refresh started failing an hour ago still has a
    # value worth acting on, and says `failing` while it does.
    usable = bool(
        serve and state in ("current", "failing", "not_a_number")
        and age is not None and -CLOCK_SLACK_SEC <= age <= int(row["stale_after_sec"])
    )
    invalidated = state in ("input_lost", "input_retracted", "input_stale")
    return {
        "slug": row["slug"],
        "name": row["name"],
        "unit": row["unit"],
        "value": _value_of(value_row) if serve else None,
        "version": value_row["version"] if serve else None,
        "state": state,
        "usable": usable,
        "staleReason": reason,
        "computedAt": _iso(value_row["computed_at"]) if serve else None,
        "ageSec": age,
        "staleAfterSec": int(row["stale_after_sec"]),
        # A confidence computed against evidence that has since been retracted is
        # not a smaller confidence — it is an undefined one.
        "confidence": None if (not serve or invalidated) else value_row["confidence"],
        "confidenceBasis": (
            "not_computed" if not serve else
            "invalidated_by_input" if invalidated else value_row["confidence_basis"]
        ),
        "confidenceMeaning": (
            # "This signal has never computed a value" was served for a RETRACTED
            # signal, which had computed one and had it withdrawn.
            f"This signal's v{retraction['version']} was withdrawn; see `retraction`. No value is served."
            if state == "retracted" and retraction else
            "The last refresh produced a non-finite number, so there is no value to be confident "
            "about." if state == "not_a_number" and not serve else
            "This signal has never computed a value." if not serve else
            "An input this value was derived from is no longer usable, so its confidence is "
            "undefined rather than merely lower." if invalidated else
            evidence.get("confidenceMeaning") or ""
        ),
        "evidenceCount": int(value_row["evidence_count"]) if serve else 0,
        "producedByRun": value_row["pipeline_run_id"] if serve else None,
        # A withdrawal that leaves no mark on the envelope is undone by the next
        # refresh with nothing to show it ever happened. This survives v2, v3 and
        # every later version: the record of a retraction is permanent.
        "retraction": retraction,
        "refresh": {
            "lastAttemptAt": _iso(row["last_attempt_at"]),
            "lastOutcome": row["last_outcome"],
            "consecutiveFailures": failures,
            "failingSince": _iso(row["failing_since"]) if failures else None,
            "lastError": row["last_error"] if failures else None,
            "nextDueAt": _iso(row["next_due_at"]),
            "enabled": bool(row["enabled"]),
            "intervalSec": row["interval_sec"],
        },
        "inputs": inputs,
    }


def _last_retraction(conn, signal_id: str) -> Optional[dict[str, Any]]:
    """The most recent withdrawal on record, whatever version is current now."""
    row = conn.execute(
        "SELECT * FROM signal_values WHERE signal_id = ? AND retracted_at IS NOT NULL"
        " ORDER BY version DESC LIMIT 1", (signal_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "version": row["version"],
        "retractedAt": _iso(row["retracted_at"]),
        "reason": row["retraction_reason"],
        "computedAt": _iso(row["computed_at"]),
        "producedByRun": row["pipeline_run_id"],
    }


# ---------------------------------------------------------------------------
# Retraction — supersession, not deletion
# ---------------------------------------------------------------------------
def retract(slug: str, reason: str) -> dict[str, Any]:
    reason = (reason or "").strip()
    if not reason:
        raise SignalError("a retraction needs a reason: an unexplained withdrawal is not a record")
    with store.connect() as conn:
        row = _signal_row(conn, slug)
        if not row:
            raise SignalError(f"no signal {slug!r}")
        value = _latest_value(conn, row["id"])
        if value is None:
            raise SignalError(f"{slug!r} has never computed a value, so there is nothing to retract")
        if value["retracted_at"]:
            raise SignalError(f"{slug!r} v{value['version']} is already retracted")
        conn.execute(
            "UPDATE signal_values SET retracted_at = ?, retraction_reason = ? WHERE id = ?",
            (_sql(_now()), reason, value["id"]),
        )
        # A withdrawal the clock undoes in one interval is not a withdrawal.
        # `clock-demo` ships with `interval_sec = 300`: retract it on stage and
        # the scheduler republished it as `current` five minutes later, and any
        # unauthenticated POST /refresh did it instantly. Stopping the schedule
        # makes resuming a deliberate act (PATCH enabled=true), and `retraction`
        # on the envelope keeps the record even after a v2 publishes.
        conn.execute(
            "UPDATE signals SET enabled = 0, next_due_at = NULL WHERE id = ?", (row["id"],)
        )
    return get_signal(slug)  # type: ignore[return-value]


def remove_input(slug: str, upstream_slug: str) -> dict[str, Any]:
    """Drop a dependency edge whose upstream is GONE. The way out of a brick.

    Losing an upstream workspace left a downstream `usable: false` forever:
    twelve operations and not one of them removed a signal or an edge, so the
    only escape was deleting the downstream's workspace too — which burns its
    slug, since slugs are UNIQUE and nothing deletes them.

    Refused while the upstream still exists: quietly rewriting a LIVE lineage
    would change what a published value claims to be derived from. And dropping
    the edge does not launder the value that was computed under it — the value
    row's `evidence.inputs` still names the dropped input, so `_state` reports
    `input_stale` until the signal is actually recomputed.
    """
    with store.connect() as conn:
        row = _signal_row(conn, slug)
        if not row:
            raise SignalError(f"no signal {slug!r}")
        edge = conn.execute(
            "SELECT * FROM signal_inputs WHERE downstream_id = ? AND upstream_slug = ?",
            (row["id"], upstream_slug),
        ).fetchone()
        if not edge:
            raise SignalError(f"{slug!r} does not declare {upstream_slug!r} as an input")
        if edge["upstream_id"] is not None:
            raise SignalError(
                f"{upstream_slug!r} still exists, so this edge is a live part of {slug!r}'s "
                "definition and cannot be dropped; only an input whose signal is gone can be"
            )
        conn.execute(
            "DELETE FROM signal_inputs WHERE downstream_id = ? AND upstream_slug = ?",
            (row["id"], upstream_slug),
        )
        if row["interval_sec"] and row["enabled"]:
            conn.execute("UPDATE signals SET next_due_at = ? WHERE id = ?", (_sql(_now()), row["id"]))
    return get_signal(slug)  # type: ignore[return-value]


def note_project_deletion(conn, project_id: str) -> int:
    """Stamp WHEN each surviving edge lost its upstream. Returns how many.

    Called from `store.delete_project` BEFORE the DELETE, while `upstream_id`
    still resolves. The edge itself survives the cascade (`upstream_id` is ON
    DELETE SET NULL beside a NOT NULL `upstream_slug`), so the downstream can
    already name WHAT it lost; this adds when, so the account is a date and not
    just an absence.

    Deliberately does NOT retract the downstream's own value. Its value was
    honestly computed at the time and is still worth seeing; what changed is its
    STANDING, and `input_retracted` says exactly that while still serving it.
    Retracting it instead would serve nothing and lose the distinction between
    "this number was wrong" and "this number rests on something that is gone".
    """
    rows = conn.execute("SELECT id FROM signals WHERE project_id = ?", (project_id,)).fetchall()
    if not rows:
        return 0
    marks = ",".join("?" * len(rows))
    cur = conn.execute(
        f"UPDATE signal_inputs SET upstream_lost_at = ? WHERE upstream_lost_at IS NULL"
        f" AND upstream_id IN ({marks})",
        (_event_time(), *[r["id"] for r in rows]),
    )
    return cur.rowcount or 0


def downstream_dependents(project_id: str) -> list[dict[str, str]]:
    """Signals in OTHER workspaces that would stop being usable. For the warning."""
    with store.connect() as conn:
        return [
            {"slug": r["slug"], "dependsOn": r["upstream_slug"], "projectId": r["project_id"]}
            for r in conn.execute(
                "SELECT d.slug, d.project_id, e.upstream_slug FROM signal_inputs e "
                "JOIN signals u ON u.id = e.upstream_id "
                "JOIN signals d ON d.id = e.downstream_id "
                "WHERE u.project_id = ? AND d.project_id != ?",
                (project_id, project_id),
            ).fetchall()
        ]


# ---------------------------------------------------------------------------
# Confidence — three bases, and `null` is one of the answers
# ---------------------------------------------------------------------------
def _numbers(raw: Any) -> Optional[list[float]]:
    if not isinstance(raw, (list, tuple)) or not raw:
        return None
    out = []
    for item in raw:
        # NaN/inf were admitted and written into `evidence` as bare NaN/Infinity,
        # which is not valid JSON to any strict reader.
        if isinstance(item, bool) or not isinstance(item, (int, float)) or not _finite(float(item)):
            return None
        out.append(float(item))
    return out


def confidence_from(extracted: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    """Return {confidence, basis, meaning, evidenceCount, evidence}.

    `agreement` is the primary basis because it is measured, model-free, and it
    makes "record that sources disagreed" and "compute a confidence" the SAME
    mechanism rather than two. Anything without a basis gets `null`, which is a
    first-class answer, not a gap.
    """
    value = extracted.get("value")
    tolerance = float(spec.get("tolerance") or 0.05)
    evidence: dict[str, Any] = {}
    count = extracted.get("evidence_count")
    count = int(count) if isinstance(count, (int, float)) and not isinstance(count, bool) else 0

    values = _numbers(extracted.get("values"))
    if values and len(values) >= 3:
        median = statistics.median(values)
        band = abs(median) * tolerance if median else tolerance
        agreeing = sum(1 for v in values if abs(v - median) <= band)
        evidence["disagreement"] = {
            "n": len(values), "agreeing": agreeing,
            "spread": round(max(values) - min(values), 6), "tolerance": tolerance,
            "median": round(median, 6), "values": [round(v, 6) for v in values],
        }
        return {
            "confidence": round(agreeing / len(values), 3),
            "basis": "agreement",
            "meaning": (
                f"{agreeing} of {len(values)} contributing sources fell within "
                f"±{tolerance:.0%} of the median."
            ),
            "evidenceCount": count or len(values),
            "evidence": evidence,
        }

    ci = _numbers(extracted.get("ci"))
    if ci and len(ci) == 2 and isinstance(value, (int, float)) and not isinstance(value, bool) \
            and _finite(float(value)) and value:
        low, high = sorted(ci)
        width = high - low
        # Two questions the relative-width formula never asked. A CI of
        # [0.1, 0.2] around a value of 100 was published as confidence 0.999,
        # and a zero-width CI as exactly 1.0 — certainty from a degenerate
        # bootstrap. Both are numbers a user would act on whose meaning is
        # undefined, which is the whole defect class this module is against.
        if not (low <= float(value) <= high):
            return _no_basis(
                count, evidence,
                f"An interval was supplied but it does not contain the value: {value} is outside "
                f"[{low}, {high}], so it is not an interval about this estimate and no confidence "
                "can be read from its width."
            )
        if width == 0:
            return _no_basis(
                count, evidence,
                "The supplied interval has zero width. That is a degenerate estimate, not "
                "certainty, so no confidence is computed from it."
            )
        conf = max(0.0, min(1.0, 1.0 - width / abs(float(value))))
        evidence["ciLow"], evidence["ciHigh"] = low, high
        return {
            "confidence": round(conf, 3),
            "basis": "interval",
            "meaning": f"The interval is ±{(width / 2) / abs(float(value)):.1%} of the point estimate.",
            "evidenceCount": count,
            "evidence": evidence,
        }

    return _no_basis(count, evidence, (
        "No basis for a confidence figure exists for this value: it is a single reading "
        "with no interval and no independent sources to agree or disagree."
    ))


def _no_basis(count: int, evidence: dict[str, Any], meaning: str) -> dict[str, Any]:
    """`null` with a stated reason. Not a gap — one of the three answers."""
    return {"confidence": None, "basis": "not_computed", "meaning": meaning,
            "evidenceCount": count, "evidence": evidence}


# ---------------------------------------------------------------------------
# Refresh — one code path, two triggers
# ---------------------------------------------------------------------------
def _claim(conn, signal_id: str) -> bool:
    """Conditional UPDATE. rowcount 0 means someone else got it first.

    The claim is a LEASE: a claim older than `CLAIM_LEASE_SEC` may be taken over,
    so a refresh killed between the claim and the write does not park its signal
    forever waiting for a process restart. Within the lease the UPDATE is the
    whole concurrency story and holds across processes.
    """
    cur = conn.execute(
        "UPDATE signals SET claimed_at = ? WHERE id = ? AND (claimed_at IS NULL OR claimed_at < ?)",
        (_sql(_now()), signal_id, _sql(_now() - timedelta(seconds=CLAIM_LEASE_SEC))),
    )
    return bool(cur.rowcount)


def _backoff_sec(row, failures: int) -> Optional[int]:
    interval = row["interval_sec"]
    if not interval:
        return None
    return int(interval) * min(2 ** max(0, failures - 1), MAX_BACKOFF_MULTIPLE) if failures else int(interval)


def refresh(slug: str) -> dict[str, Any]:
    """Run the standing pipeline once and record the outcome. Never raises on a
    pipeline failure — a failed refresh is a RECORDED fact, not an exception."""
    from app.engines.pipeline_engine import PipelineEngine

    with store.connect() as conn:
        row = _signal_row(conn, slug)
        if not row:
            raise SignalError(f"no signal {slug!r}")
        latest = _latest_value(conn, row["id"])
        if latest is not None and latest["retracted_at"] and not row["enabled"]:
            raise SignalError(
                f"{slug!r} v{latest['version']} was retracted on {_iso(latest['retracted_at'])} and its "
                "schedule was stopped. Re-enable it deliberately (PATCH enabled=true) to publish a new "
                "version — a withdrawal any unauthenticated refresh undoes is not a withdrawal."
            )
    # One refresh at a time, process-wide, REFUSED rather than queued: an
    # unauthenticated endpoint that occupies a threadpool slot for the length of
    # a pipeline run is a denial of service against every other route.
    if not _REFRESH_SLOT.acquire(blocking=False):
        raise SignalBusy(
            "another signal refresh is already running; this machine runs one at a time"
        )
    try:
        with store.connect() as conn:
            row = _signal_row(conn, slug)
            if not row:
                raise SignalError(f"no signal {slug!r}")
            if not _claim(conn, row["id"]):
                raise SignalBusy(f"a refresh of {slug!r} is already running")

        signal_id, spec = row["id"], json.loads(row["output_spec"])
        summary: Optional[dict[str, Any]] = None
        error: Optional[str] = None
        outcome = "failed"
        try:
            summary = PipelineEngine.run(
                row["pipeline_id"], dataset_path=row["dataset_path"], output_spec=spec,
            )
            if summary.get("status") != "complete":
                error = f"the pipeline failed at step {summary.get('failedAtStep')}"
            else:
                extracted = summary.get("outputValue") or {}
                if not extracted.get("ok"):
                    error = str(extracted.get("reason") or "the run produced no value at the declared key")
                    # `_extract_output` now refuses a non-finite itself rather
                    # than handing one back as ok — which is right, since every
                    # OTHER consumer of it was receiving the NaN. But its refusal
                    # arrives as `ok=False`, and this branch is checked first, so
                    # a NaN answer was being reported as `failed`: "the run
                    # crashed" instead of "the run ran and its answer was not a
                    # number". Two facts a user acts on differently, and the
                    # whole reason this outcome word exists.
                    if extracted.get("notFinite"):
                        outcome = "not_a_number"
                elif not _finite(extracted.get("value")):
                    # Its own outcome word, because "the run crashed" and "the run
                    # ran and its answer was NaN" are acted on differently.
                    outcome = "not_a_number"
                    error = (
                        f"the pipeline completed and its declared answer at key "
                        f"{spec.get('key')!r} was {extracted.get('value')!r}, which is not a finite "
                        "number; no value was published"
                    )
        except Exception as e:  # a broken pipeline must not stop the clock
            error = f"{type(e).__name__}: {e}"[:300]

        now = _sql(_now())
        with store.connect() as conn:
            fresh = _signal_row(conn, slug)
            if fresh is None:  # deleted mid-refresh; nothing left to record against
                return {"slug": slug, "outcome": "failed",
                        "error": "the signal was deleted while it refreshed"}
            if error is None and summary is not None:
                _insert_value(conn, signal_id, summary, spec)
                conn.execute(
                    "UPDATE signals SET last_attempt_at = ?, last_outcome = 'ok', last_error = NULL,"
                    " consecutive_failures = 0, failing_since = NULL, claimed_at = NULL,"
                    " next_due_at = ? WHERE id = ?",
                    (now, _due(fresh, 0), signal_id),
                )
                # Nudge downstreams so a composed graph converges without a queue.
                conn.execute(
                    "UPDATE signals SET next_due_at = ? WHERE interval_sec IS NOT NULL AND enabled = 1"
                    " AND id IN (SELECT downstream_id FROM signal_inputs WHERE upstream_id = ?)",
                    (now, signal_id),
                )
            else:
                failures = int(fresh["consecutive_failures"] or 0) + 1
                conn.execute(
                    "UPDATE signals SET last_attempt_at = ?, last_outcome = ?, last_error = ?,"
                    " consecutive_failures = ?, failing_since = COALESCE(failing_since, ?),"
                    " claimed_at = NULL, next_due_at = ? WHERE id = ?",
                    (now, outcome, _scrub_error(error)[:500], failures, now,
                     _due(fresh, failures), signal_id),
                )
        return {"slug": slug, "outcome": "ok" if error is None else outcome, "error": error,
                "signal": get_signal(slug)}
    finally:
        _REFRESH_SLOT.release()


def _due(row, failures: int) -> Optional[str]:
    delta = _backoff_sec(row, failures)
    return None if delta is None else _sql(_now() + timedelta(seconds=delta))


def _insert_value(conn, signal_id: str, summary: dict[str, Any], spec: dict[str, Any]) -> None:
    extracted = summary["outputValue"]
    value = extracted.get("value")
    if not _finite(value):
        # Belt and braces beside the check in `refresh`: this is the one function
        # that writes a value row, so no future caller can publish a NaN either.
        raise SignalError("a non-finite value is not a value and is never stored")
    conf = confidence_from(extracted, spec)
    # The value row records which upstream VERSIONS it consumed, so "computed
    # from v11 while v12 exists" is detectable on read rather than invisible.
    consumed = []
    for edge in conn.execute(
        "SELECT * FROM signal_inputs WHERE downstream_id = ?", (signal_id,)
    ).fetchall():
        up_version = None
        if edge["upstream_id"]:
            latest = _latest_value(conn, edge["upstream_id"])
            up_version = latest["version"] if latest else None
        consumed.append({"slug": edge["upstream_slug"], "version": up_version})
    evidence = dict(conf["evidence"])
    evidence["inputs"] = consumed
    evidence["confidenceMeaning"] = conf["meaning"]
    evidence["datasetSha256"] = summary.get("datasetSha256")

    row = conn.execute(
        "SELECT MAX(version) AS v FROM signal_values WHERE signal_id = ?", (signal_id,)
    ).fetchone()
    version = int((row["v"] or 0) + 1)
    numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
    conn.execute(
        "INSERT INTO signal_values (id, signal_id, version, value_num, value_text, confidence,"
        " confidence_basis, evidence_count, evidence, pipeline_run_id, computed_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (f"sv-{uuid.uuid4().hex[:10]}", signal_id, version,
         float(value) if numeric else None, None if numeric else str(value),
         conf["confidence"], conf["basis"], conf["evidenceCount"],
         json.dumps(evidence, default=str), summary.get("runId"), _event_time()),
    )


# ---------------------------------------------------------------------------
# The clock
# ---------------------------------------------------------------------------
def due_slugs() -> list[str]:
    with store.connect() as conn:
        return [
            r["slug"] for r in conn.execute(
                "SELECT slug FROM signals WHERE enabled = 1 AND claimed_at IS NULL"
                " AND next_due_at IS NOT NULL AND next_due_at <= ?"
                " ORDER BY next_due_at", (_sql(_now()),),
            ).fetchall()
        ]


def tick() -> dict[str, Any]:
    """One scheduling pass. Refreshes every due signal, serially.

    ponytail: serial by design — one refresh at a time process-wide, because
    `PipelineEngine.run` writes intermediates into the shared project workspace.
    If throughput ever matters, the claim column already makes parallel refresh
    of DIFFERENT signals correct; the workspace isolation is the missing half.
    """
    done: list[dict[str, Any]] = []
    for slug in due_slugs():
        try:
            result = refresh(slug)
        except SignalBusy:
            continue
        except Exception as e:  # pragma: no cover - the clock must not die
            logger.error("signal %s refresh raised: %s", slug, e)
            continue
        done.append({"slug": slug, "outcome": result["outcome"], "error": result.get("error")})
    return {"refreshed": len(done), "results": done}


def reconcile_claims() -> int:
    """Count EXPIRED claims as failures. An interrupted refresh that simply
    vanished would leave a signal that never got a fresh value and never said
    anything went wrong — the same hole `reconcile_interrupted_runs()` fills.

    It used to clear EVERY claim, on the premise that nothing can be refreshing
    at process start. That premise is what the two-process story denies, and it
    was reproduced clearing a LIVE claim: a false `failing` recorded against a
    refresh that succeeded, and a second refresh admitted into the same project
    workspace while the first was still writing there. Only a claim older than
    `CLAIM_LEASE_SEC` is now assumed dead — see the ceiling noted on it.
    """
    now = _sql(_now())
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM signals WHERE claimed_at IS NOT NULL AND claimed_at < ?",
            (_sql(_now() - timedelta(seconds=CLAIM_LEASE_SEC)),),
        ).fetchall()
        for row in rows:
            failures = int(row["consecutive_failures"] or 0) + 1
            conn.execute(
                "UPDATE signals SET claimed_at = NULL, last_attempt_at = ?, last_outcome = 'failed',"
                " last_error = ?, consecutive_failures = ?, failing_since = COALESCE(failing_since, ?),"
                " next_due_at = ? WHERE id = ?",
                (now, "the refresh was interrupted by a restart and produced no value",
                 failures, now, _due(row, failures), row["id"]),
            )
    return len(rows)


async def clock(interval_sec: int = TICK_SEC) -> None:
    """The in-process clock. Started from `main.lifespan`.

    Due-ness lives in the DATABASE, not in this timer: uvicorn runs with
    --reload, so this coroutine dies on every file save. `next_due_at` survives
    that and a restart resumes exactly where it left off.

    What this cannot do, plainly: refresh while the app is closed (needs Windows
    Task Scheduler hitting POST /internal/tick, or a service wrapper), guarantee
    exactly-once (a crash between the run and the INSERT loses the value and
    reports a failure), cron syntax, or two machines.
    """
    import asyncio

    while True:
        try:
            await asyncio.sleep(interval_sec)
            result = await asyncio.to_thread(tick)
            if result["refreshed"]:
                logger.info("signal clock refreshed %d signal(s)", result["refreshed"])
        except asyncio.CancelledError:
            raise
        except Exception as e:  # pragma: no cover - the clock must outlive one bad tick
            logger.error("signal clock tick failed: %s", e)


__all__ = [
    "MIN_INTERVAL_SEC", "STATES", "SignalBusy", "SignalError", "clock",
    "confidence_from", "create_signal", "downstream_dependents", "due_slugs",
    "get_signal", "history", "lineage", "list_signals", "note_project_deletion",
    "reconcile_claims", "refresh", "remove_input", "retract", "tick",
    "update_signal", "validate_output_spec",
]
