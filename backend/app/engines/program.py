"""The research PROGRAM — every verdict this workspace has ever reached, in order.

The gap this closes
-------------------
Labrynn could already judge one test well. `adjudicate` returns six verdicts, a
re-registration cannot launder a refutation, and `Hypothesis.history` survives
serialisation. All of that is true WITHIN A RUN. Across runs there was nothing:
`hypotheses` keeps one `status` word per row and is written `INSERT OR REPLACE`,
so the second test of a claim overwrote the first and the sequence — the only
thing that can say *when* something stopped working — was gone.

That sequence is the product. A coding agent writes the pipeline; what it does
not do is remember that this signal held from March to June, weakened in July,
and reversed sign in August, and that the reason the last two attempts were
abandoned is written down. VISION calls this "the durable asset", and it is one
append-only journal plus five `SELECT`s.

The six questions, and where each is answered
---------------------------------------------
    which hypotheses were tested, verdict   `trajectory`
    which signals failed, and WHY           `dead_ends`
    which assumptions changed, and when     `trajectory` on an assumption key
    when a relationship stopped working     `stopped_working`
    did the new model beat the previous     `trajectory` on a model key
    what to investigate next                `open_questions`

One vocabulary, deliberately
----------------------------
A model comparison, an assumption check and a hypothesis test are recorded with
the SAME verdict words, because they are the same kind of claim: "this holds".
"v2 beats v1" that stops being true is a relationship that stopped working, and
it should reach the user through the same reader as any other. `kind` is a label
for rendering, not a second schema — a second vocabulary here would guarantee
that `stopped_working` silently ignored two thirds of the program.

Derived on read, never stored
-----------------------------
There is no `status` column. `run_ledger.py` argues this and it is right: a
stored `current`/`stale` flag IS the "presented as current" defect wearing a
schema, because it can disagree with the rows it summarises. Status is computed
from the whole trajectory every time it is asked for. The cost is a `SELECT` per
question; the benefit is that the summary cannot lie about the journal.

Append-only, retraction never deletion
--------------------------------------
`memory.py` already models this for user assertions: a fact is superseded, never
erased, because "I used to think X" is itself worth knowing. The same rule
applies harder here — a verdict that can be deleted is a verdict that means
nothing. `retract` APPENDS a dated, attributed retraction naming the entry it
overturns; readers skip the retracted entry and the retraction stays visible.

Storage: the `socratic` journal, one row per entry, no migration
----------------------------------------------------------------
`socratic` is a generic per-project JSON journal keyed by `kind`, and `memory.py`
already borrows it under `kind="memory"` to avoid a schema change in a file it
does not own. This uses `kind="program"` the same way, with one difference that
matters: memory writes a full SNAPSHOT per turn, and this writes ONE ROW PER
ENTRY. Two reasons, and the second is a bug the snapshot shape would have.

  1. A snapshot is O(n) bytes per write, so a six-month program pays O(n^2) —
     the exact horizon this table exists to reach.
  2. Read-modify-write LOSES entries under concurrency. Adjudications come from
     `agent_loop`, and two runs in one project adjudicate at the same time. A
     verdict dropped because another run wrote first is the worst possible
     failure for a ledger whose whole claim is that nothing is lost.

`save_socratic` is already a plain INSERT, so appending is free. Reading back
needs an ordered scan of the kind, which `latest_socratic` cannot express, so
this module opens `store.connect()` directly — the same thing `retriever.py`
does five times over. Ordering is `created_at, rowid`, and the rowid tiebreak is
load-bearing: entries written inside the same second are otherwise unordered,
and their order is the entire point.

No model calls. Every answer here is a comparison between recorded dicts.

Who must call this
------------------
An engine with no caller is this project's signature defect, so the three call
sites are named here rather than left to be rediscovered. None of them is in a
file this module owns; each is one statement.

  1. `agent_loop.AgentLoop._adjudicate_test`, immediately after
     `entry["verdict"] = verdict.to_dict()` and before `return verdict` — the
     ONE place in the codebase a verdict is produced::

         try:
             from app.engines import program
             program.record(self.project_id, program.from_adjudication(
                 verdict, run_id=self.run_id, key=key,
                 out_of_sample=self._walk_forward_for(result) or {}))
         except Exception:
             logger.warning("program ledger write failed for %s", key, exc_info=True)

     `key=` is now only a FALLBACK. `from_adjudication` derives the ledger key
     from the claim itself (`claim_key`: feature, target, controls, measure),
     because the loop's own registration key is a feature name or a position and
     neither identifies a claim. The call site above needs no change.

     `key`, `result` and `verdict` are all already local; `self.project_id` and
     `self.run_id` are set in `__init__`. `_walk_forward_for(result)` is the
     same call the `robustness=` kwarg above already makes, so the entry records
     the out-of-sample evidence the verdict was reached on rather than a second,
     possibly different, lookup.

     Wrapped, because a ledger write must not kill a run — the same rule the
     adjudication itself already follows six lines above.

  2. `capabilities._train_model`, after `report = result["report"]` — the one
     place both the agent loop and the API reach training, so a champion
     recorded here cannot be recorded twice or missed once::

         from app.engines import program

         wf = report.get("walk_forward") or {}
         if project_id and wf.get("ran"):
             program.record(project_id, {
                 "kind": program.KIND_MODEL,
                 "key": f"model:{report.get('target')}",
                 "claim": f"{report.get('selected')} beats the best honest baseline "
                          f"for {report.get('target')}",
                 "run_id": run_id or "",
                 "verdict": ("supported" if wf.get("verdict") == "ROBUST"
                             else "supported_in_sample_only" if wf.get("verdict") == "NOT_ROBUST"
                             else "inconclusive"),
                 "reason": wf.get("sentence") or wf.get("reason") or "",
                 "value": wf.get("differential"),
                 "effect_measure": "coefficient",
                 "out_of_sample": wf,
             })

     `differential` is the out-of-sample margin over the best baseline, so its
     null is 0.0 and a champion that falls behind reverses sign — which is what
     makes "v2 no longer beats v1" arrive through `stopped_working` rather than
     needing a fourth list.

  3. `api/projects.py`, the chat route, beside the other durable blocks::

         context_blocks.append(program.render_for_context(project_id))

     After `context_blocks = ctx.as_blocks()`, next to the ethics screening
     block. It is budgeted, so it cannot repeat the 41k-token incident.
"""
from __future__ import annotations

import json
import logging
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Optional

from app import store

logger = logging.getLogger("labrynn.program")

#: The `socratic` journal key. See the module docstring: a row per entry, not a
#: snapshot. Nothing UPDATEs or DELETEs this table.
STORE_KIND = "program"

#: What each entry is ABOUT. A label for rendering and filtering only — every
#: kind shares one verdict vocabulary so one reader sees the whole program.
KIND_TEST = "test"              # an adjudicated hypothesis
KIND_MODEL = "model"            # challenger vs the standing champion
KIND_ASSUMPTION = "assumption"  # a precondition that held, or stopped holding
KIND_QUESTION = "question"      # registered to investigate; no verdict yet

#: The verdict that means "the claim held this time". Kept as the single literal
#: so a new AdjudicationVerdict cannot silently become "held".
HELD = "supported"

#: It did not hold, and the claim is the thing that failed.
BREAKING = frozenset({"refuted", "assumption_violated", "supported_in_sample_only"})

#: It did not hold, and the TEST is the thing that failed. A user acts on this
#: differently — more data or a different instrument, not a regime change — so
#: it must never be merged with BREAKING.
WEAKENING = frozenset({"inconclusive", "test_mismatch"})

# ---------------------------------------------------------------------------
# Program status. Eight answers because a user acts on eight different things.
# Never stored; see the module docstring.
# ---------------------------------------------------------------------------
NEVER_TESTED = "never_tested"        # registered, no verdict has ever landed
HOLDING = "holding"                  # the latest test held, and it never failed
CONTESTED = "contested"              # the latest test held; an earlier one refuted it
INCONCLUSIVE = "inconclusive"        # never held; the last test could not decide
DEAD_END = "dead_end"                # never held; the last test says it does not
WEAKENED = "weakened"                # held once, and the latest test cannot say
STOPPED_WORKING = "stopped_working"  # held once, and the latest test refutes it
REVERSED = "reversed"                # held once, and the effect has changed sign

#: The three that mean "this used to hold and no longer does". Ordered worst
#: first; `stopped_working()` returns all three, each labelled with its own
#: status, because "it reversed" and "we can no longer tell" are not one fact.
NO_LONGER_HOLDING = (REVERSED, STOPPED_WORKING, WEAKENED)


def claim_key(
    *,
    feature: str = "",
    target: str = "",
    controls: Any = (),
    effect_measure: str = "",
    claim: str = "",
    kind: str = KIND_TEST,
) -> str:
    """The identity of a CLAIM, stable across runs. THE key constructor.

    A feature is not a claim. `agent_loop` keyed the ledger by feature name, so
    "support tickets raise CHURN" (supported, March) and "support tickets raise
    REVENUE" (refuted, August) landed on one key `tickets` and the block
    announced a regime change that never happened — in the one feature whose
    entire purpose is telling the user when something stopped being true. A
    positional key (`plan-h1`, `h3`) is the same defect inverted: it names a
    different claim in every run, so a six-month trajectory on it is a splice.

    What makes two tests tests of the same thing is what `adjudicate` already
    judges them on: the feature, the target, the controls the effect is claimed
    to survive, and the measure the claim is stated in. All four are in the
    entry already; this puts them in the key, where a trajectory can see them.

        tickets->churned@odds_ratio
        tickets->revenue@odds_ratio          a DIFFERENT claim, its own history
        tickets->churned@odds_ratio+plan,region

    Controls are sorted, because "controlling for plan and region" and
    "controlling for region and plan" are one claim. The effect measure is in
    the key on purpose: `status` compares `direction` across entries, and a
    direction is only comparable against its OWN null, so a trajectory that
    silently changed measure was comparing two sides of two different nulls.

    With neither feature nor target recorded there is nothing structural to key
    on, so the CONTENT of the claim is hashed. That is not as good as a
    structural key — a reworded restatement starts a new trajectory — but it is
    the only remaining alternative to a position, and a splice of unrelated
    hypotheses is the worse error.

    Returns "" when there is nothing at all to key on; the caller supplies its
    own fallback, which is the only place a positional key is still acceptable.
    """
    def flat(text: Any) -> str:
        return " ".join(str(text or "").strip().lower().split())

    feature, target = flat(feature), flat(target)
    measure = flat(effect_measure)
    if feature or target:
        key = f"{feature or '?'}->{target or '?'}"
        if measure and measure != "unspecified":
            key += f"@{measure}"
        named = sorted({flat(c) for c in (controls or []) if flat(c)})
        if named:
            key += "+" + ",".join(named)
        return key
    text = flat(claim)
    if text:
        from hashlib import sha1

        return f"{flat(kind) or KIND_TEST}:{sha1(text.encode('utf-8')).hexdigest()[:10]}"
    return ""


def _now() -> str:
    """The clock `socratic.created_at` uses, so payload and column agree."""
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _direction(observed: dict[str, Any]) -> str:
    """Which side of ITS OWN null the effect sits on.

    Not `value > 0`. An odds ratio's null is 1.0, an AUC's is 0.5, so a naive
    sign test would call every odds ratio positive and never see a reversal.
    The null values are imported rather than copied: a duplicated constant that
    drifts from `adjudicate` is this codebase's most common defect.
    """
    from app.engines.adjudicate import EffectMeasure, _NULL_VALUE

    value = observed.get("value")
    if value is None:
        return ""
    try:
        value = float(value)
        measure = EffectMeasure(str(observed.get("effect_measure") or "unspecified"))
    except (TypeError, ValueError):
        return ""
    null = _NULL_VALUE.get(measure, 0.0)
    if value > null:
        return "positive"
    if value < null:
        return "negative"
    return "null"


@dataclass
class Entry:
    """One thing the program learned, at one moment, in one run."""

    id: str
    at: str
    kind: str
    #: What the entry is about. The join key of the whole ledger, and it must
    #: identify the CLAIM, not the feature: see `claim_key`, which is the one
    #: constructor for it. A key that is only a feature name merges two
    #: different claims into one fabricated trajectory; a positional one
    #: (`plan-h1`) names a different claim every run.
    key: str
    claim: str = ""
    run_id: str = ""
    #: What THIS test found. Not `standing_verdict`: that one reports the
    #: earliest blocking verdict within a hypothesis's own history, which is
    #: right for a run report and wrong here — it would make every trajectory
    #: after the first failure read as a flat line and no relationship could
    #: ever be seen to stop working. Both are kept; the trajectory uses this one.
    verdict: str = ""
    standing_verdict: str = ""
    reason: str = ""
    #: Why this line of enquiry was abandoned, when the adjudication's own reason
    #: is not the whole story ("the vendor stopped publishing the series").
    dead_end_reason: str = ""
    value: Optional[float] = None
    ci: Optional[list[float]] = None
    p_value: Optional[float] = None
    n: Optional[int] = None
    effect_measure: str = ""
    direction: str = ""
    feature: str = ""
    target: str = ""
    controls: list[str] = field(default_factory=list)
    #: `walk_forward`'s verdict/differential for this attempt, when there was one.
    out_of_sample: dict[str, Any] = field(default_factory=dict)
    #: Id of the entry this one overturns. Set only on a retraction.
    retracts: str = ""

    @property
    def held(self) -> bool:
        return self.verdict == HELD

    @property
    def is_retraction(self) -> bool:
        return bool(self.retracts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "at": self.at, "kind": self.kind, "key": self.key,
            "claim": self.claim, "runId": self.run_id, "verdict": self.verdict,
            "standingVerdict": self.standing_verdict, "reason": self.reason,
            "deadEndReason": self.dead_end_reason, "value": self.value,
            "ci": self.ci, "pValue": self.p_value, "n": self.n,
            "effectMeasure": self.effect_measure, "direction": self.direction,
            "feature": self.feature, "target": self.target,
            "controls": list(self.controls), "outOfSample": dict(self.out_of_sample),
            "retracts": self.retracts,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Entry":
        def num(key: str) -> Optional[float]:
            raw = d.get(key)
            try:
                return None if raw is None else float(raw)
            except (TypeError, ValueError):
                return None

        n = d.get("n")
        return cls(
            id=str(d.get("id") or f"pe-{uuid.uuid4().hex[:12]}"),
            at=str(d.get("at") or ""),
            kind=str(d.get("kind") or KIND_TEST),
            key=str(d.get("key") or ""),
            claim=str(d.get("claim") or ""),
            run_id=str(d.get("runId") or d.get("run_id") or ""),
            verdict=str(d.get("verdict") or ""),
            standing_verdict=str(d.get("standingVerdict") or d.get("standing_verdict") or ""),
            reason=str(d.get("reason") or ""),
            dead_end_reason=str(d.get("deadEndReason") or d.get("dead_end_reason") or ""),
            value=num("value"),
            ci=list(d["ci"]) if isinstance(d.get("ci"), (list, tuple)) else None,
            p_value=num("pValue") if "pValue" in d else num("p_value"),
            n=int(n) if isinstance(n, (int, float)) else None,
            effect_measure=str(d.get("effectMeasure") or d.get("effect_measure") or ""),
            direction=str(d.get("direction") or ""),
            feature=str(d.get("feature") or ""),
            target=str(d.get("target") or ""),
            controls=[str(c) for c in (d.get("controls") or [])],
            out_of_sample=dict(d.get("outOfSample") or d.get("out_of_sample") or {}),
            retracts=str(d.get("retracts") or ""),
        )


@dataclass
class Trajectory:
    """Every verdict one claim has received, and what that sequence means."""

    key: str
    entries: list[Entry] = field(default_factory=list)

    @property
    def verdicts(self) -> list[Entry]:
        """Entries that carry a verdict, oldest first. Questions carry none."""
        return [e for e in self.entries if e.verdict]

    @property
    def latest(self) -> Optional[Entry]:
        return self.verdicts[-1] if self.verdicts else None

    @property
    def last_held(self) -> Optional[Entry]:
        return next((e for e in reversed(self.verdicts) if e.held), None)

    @property
    def first_held(self) -> Optional[Entry]:
        return next((e for e in self.verdicts if e.held), None)

    @property
    def broke_at(self) -> Optional[Entry]:
        """The first non-holding verdict AFTER the claim last held.

        This is the "when" in "when did it stop working" — not the latest entry,
        which may be the fifth failed re-test months later. Found by POSITION,
        not by timestamp: `created_at` has one-second resolution and two entries
        can share it, in which case a timestamp comparison picks either.
        """
        seq = self.verdicts
        held = self.last_held
        if held is None:
            return None
        return next((e for e in seq[seq.index(held) + 1:] if not e.held), None)

    @property
    def standing(self) -> str:
        """The earliest BLOCKING verdict this claim ever received, or "".

        `adjudicate`'s whole anti-p-hacking doctrine, carried across runs: "a
        pre-registered claim that failed on one sample is not cleared by
        re-testing it on another." Within a run `standing_verdict` enforces it.
        Across runs the loop starts from a fresh `Hypothesis.history`, so the
        ledger is the only place the earlier refutation still exists — and it
        was STORED here and read by nobody, which is how refuted -> re-tested ->
        supported rendered as a clean HOLDING with no trace of the refutation.

        The recorded `standing_verdict` is preferred over the entry's own
        verdict, so a within-run history that was already blocking survives.
        """
        for e in self.verdicts:
            blocking = e.standing_verdict or e.verdict
            if blocking in BREAKING:
                return blocking
        return ""

    @property
    def first_blocked(self) -> Optional[Entry]:
        """The entry that put the standing verdict there."""
        return next((e for e in self.verdicts
                     if (e.standing_verdict or e.verdict) in BREAKING), None)

    @property
    def status(self) -> str:
        latest = self.latest
        if latest is None:
            return NEVER_TESTED
        if latest.held:
            return CONTESTED if self.standing else HOLDING
        ever_held = self.first_held is not None
        if latest.verdict in WEAKENING:
            return WEAKENED if ever_held else INCONCLUSIVE
        if not ever_held:
            return DEAD_END
        held = self.last_held
        if held and held.direction and latest.direction and held.direction != latest.direction:
            return REVERSED
        return STOPPED_WORKING

    @property
    def reason(self) -> str:
        """Why it is where it is, in the words of the test that put it there."""
        latest = self.latest
        if latest is None:
            return ""
        return latest.dead_end_reason or latest.reason

    def to_dict(self) -> dict[str, Any]:
        held, broke = self.last_held, self.broke_at
        return {
            "key": self.key,
            "status": self.status,
            "standingVerdict": self.standing,
            "reason": self.reason,
            "attempts": len(self.verdicts),
            "firstHeldAt": (self.first_held.at if self.first_held else None),
            "lastHeldAt": (held.at if held else None),
            "brokeAt": (broke.at if broke else None),
            "entries": [e.to_dict() for e in self.entries],
        }


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------
def record(project_id: str, entry: dict[str, Any]) -> Entry:
    """Append one thing the program learned. Never updates, never deletes.

    A trajectory's order is the order things were WRITTEN, not the order of the
    `at` field. That is deliberate and it is what makes this a ledger: you
    cannot insert a verdict into the past, so an `at` supplied by a caller is
    the date the entry describes, never a position in the sequence. Real callers
    record as they go, so the two agree; a backfill will render dates out of
    order rather than silently reordering what the program is known to have
    concluded, and reordering is the one thing an append-only journal must not
    let its writers do.
    """
    row = Entry.from_dict({**entry})
    if row.retracts and not _RETRACTING.get():
        # `retract` is the only path that may overturn an entry, because it is
        # the only one that checks the target exists, insists on a reason and
        # files the retraction under the OVERTURNED entry's own key. Reached
        # directly, `record(retracts=...)` dropped a refuted verdict with no
        # reason, no attribution and an unrelated key — a silent delete wearing
        # an append-only journal's clothes.
        raise ValueError(
            "retracts= is not a public field: call program.retract(project_id, "
            "entry_id, reason) so the retraction is checked, dated and attributed"
        )
    row.id = f"pe-{uuid.uuid4().hex[:12]}"
    row.at = str(entry.get("at") or _now())
    if not row.direction and row.value is not None:
        # Derived HERE, not only in `from_adjudication`, because a caller that
        # records a model comparison or an assumption by hand supplies a value
        # and no direction — and a missing direction silently disables reversal
        # detection for that claim forever. One derivation, every caller.
        row.direction = _direction({"value": row.value,
                                    "effect_measure": row.effect_measure or "unspecified"})
    if not row.key:
        raise ValueError("a program entry needs a key: it is what a trajectory is keyed by")
    store.save_socratic(project_id, STORE_KIND, row.to_dict())
    logger.info("program: %s %s -> %s", row.kind, row.key, row.verdict or "(no verdict)")
    return row


#: Set only inside `retract`, so `record` can tell its own retraction from a
#: caller reaching past every guard. A ContextVar rather than a flag because two
#: runs in one project retract concurrently.
_RETRACTING: "ContextVar[bool]" = ContextVar("labrynn_program_retracting", default=False)


def retract(project_id: str, entry_id: str, reason: str, *, run_id: str = "") -> Entry:
    """Overturn an entry by APPENDING a dated retraction that names it.

    Deliberately not a delete. `memory.forget` deletes because the user is
    saying a statement should never have been recorded about them; a verdict is
    different — it was measured, it was reported, and something downstream may
    have been decided on it. Erasing it would leave the program unable to answer
    why a conclusion moved. The retracted entry stops counting toward status;
    the retraction itself is permanent and readable.
    """
    if not reason.strip():
        raise ValueError("a retraction must say why: an unexplained one is a delete")
    target = next((e for e in _all(project_id) if e.id == entry_id), None)
    if target is None:
        raise ValueError(f"no program entry {entry_id} in {project_id}")
    token = _RETRACTING.set(True)
    try:
        return record(project_id, {
            "kind": target.kind, "key": target.key, "retracts": entry_id,
            "reason": reason, "run_id": run_id, "claim": target.claim,
        })
    finally:
        _RETRACTING.reset(token)


def from_adjudication(
    adjudication: Any,
    *,
    run_id: str = "",
    key: str = "",
    kind: str = KIND_TEST,
    dead_end_reason: str = "",
    out_of_sample: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Turn what `adjudicate` already produced into a ledger entry.

    Accepts an `Adjudication` or its `to_dict()`, so the caller does not have to
    know which one it is holding. Two-thirds of the entry is already computed;
    this adds the direction (on the measure's own null) and the keys.
    """
    d = adjudication if isinstance(adjudication, dict) else adjudication.to_dict()
    hyp = d.get("hypothesis") or {}
    obs = d.get("observed") or {}
    feature = str(hyp.get("feature") or obs.get("feature") or "")
    target = str(hyp.get("target") or obs.get("target") or "")
    controls = list(obs.get("controls") or hyp.get("controls") or [])

    def declared(*values: Any) -> str:
        """The measure the CLAIM is stated in, preferring the pre-registration.

        Not `obs` first. When a run produces no recognised statistic, `observed`
        still reports `effect_measure = "unspecified"` — truthy — so the same
        claim would key as `f->t` on the attempt that could not measure it and
        `f->t@odds_ratio` on the one that could, forking one trajectory in two
        at exactly the moment a trajectory matters most.
        """
        for value in values:
            flat = str(value or "").strip().lower()
            if flat and flat != "unspecified":
                return flat
        return ""

    measure = declared(hyp.get("effect_measure"), obs.get("effect_measure"))
    # DERIVED, and the caller's `key` is only the fallback. `agent_loop` passes
    # its run-local registration key (`tickets`, `h3`, `plan-h1`) — a feature
    # name or a position, neither of which identifies a claim. Deriving here
    # rather than asking every call site to is the same rule `record` already
    # follows for `direction`: one derivation, every caller.
    return {
        "kind": kind,
        "key": claim_key(feature=feature, target=target,
                         controls=(hyp.get("controls") or controls),
                         effect_measure=measure, claim=str(hyp.get("claim") or ""),
                         kind=kind) or key or str(hyp.get("id") or "hypothesis"),
        "claim": str(hyp.get("claim") or ""),
        "run_id": run_id,
        "verdict": str(d.get("verdict") or ""),
        "standing_verdict": str(d.get("standing_verdict") or d.get("verdict") or ""),
        "reason": str(d.get("reason") or ""),
        "dead_end_reason": dead_end_reason,
        "value": obs.get("value"),
        "ci": obs.get("ci"),
        "p_value": obs.get("p_value"),
        "n": obs.get("n"),
        "effect_measure": str(obs.get("effect_measure") or ""),
        "direction": _direction(obs),
        "feature": str(hyp.get("feature") or obs.get("feature") or ""),
        "target": str(hyp.get("target") or obs.get("target") or ""),
        "controls": list(obs.get("controls") or hyp.get("controls") or []),
        "out_of_sample": dict(out_of_sample or {}),
    }


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
def _all(project_id: str) -> list[Entry]:
    """Every entry for this project, oldest first.

    `created_at, rowid` — the same order `latest_socratic` uses, and the rowid
    tiebreak is not decoration: `created_at` has one-second resolution, a run
    adjudicates several hypotheses inside one second, and an unordered
    trajectory cannot say which verdict came last.
    """
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT payload FROM socratic WHERE project_id = ? AND kind = ? "
            "ORDER BY created_at ASC, rowid ASC",
            (project_id, STORE_KIND),
        ).fetchall()
    out = []
    for row in rows:
        # `json` rather than `store._loads`: a private symbol in a file this
        # module does not own is a rename away from breaking the one reader the
        # whole program depends on. A row that will not parse is SKIPPED and
        # logged, never allowed to take the rest of the history down with it.
        try:
            payload = json.loads(row["payload"])
        except (TypeError, ValueError):
            logger.warning("unparseable program entry in %s; skipped", project_id)
            continue
        if not isinstance(payload, dict):
            continue
        entry = Entry.from_dict(payload)
        if not entry.key:
            # `record` refuses a keyless entry; the read path must enforce the
            # same invariant, or a foreign row under this shared `kind` becomes
            # a phantom claim and inflates "N recorded verdict(s)".
            continue
        out.append(entry)
    return out


def _live(project_id: str) -> tuple[list[Entry], list[Entry]]:
    """(entries that still count, retractions). Retracted entries are dropped
    from the first list and nothing is dropped from the table."""
    entries = _all(project_id)
    retractions = [e for e in entries if e.is_retraction]
    overturned = {e.retracts for e in retractions}
    return [e for e in entries if not e.is_retraction and e.id not in overturned], retractions


def trajectory(project_id: str, hypothesis_key: str) -> Trajectory:
    """Every verdict this claim has received, in order.

    A key nobody has recorded returns an EMPTY trajectory whose status is
    NEVER_TESTED, not an error and not None. "We have never looked at that" is
    an answer, and it is a different answer from "we looked and could not tell".
    """
    live, _ = _live(project_id)
    return Trajectory(key=hypothesis_key, entries=[e for e in live if e.key == hypothesis_key])


def trajectories(project_id: str) -> list[Trajectory]:
    """Every claim in the program, most recently WRITTEN first."""
    live, _ = _live(project_id)
    return _trajectories_of(live)


def _trajectories_of(live: list[Entry]) -> list[Trajectory]:
    """Group entries into claims, most recently written first.

    Ordered by WRITE position, not by `at`. `record`'s own docstring calls `at`
    "the date the entry describes, never a position in the sequence" — and this
    sort used it, so a dead end recorded this morning but dated to the window it
    covers ranked below every stale claim and was dropped at every practical
    ceiling. `live` arrives in `created_at, rowid` order, which is the ledger's
    own authoritative sequence, so the last group to receive an entry leads.
    """
    by_key: dict[str, list[Entry]] = {}
    for e in live:
        by_key.setdefault(e.key, []).append(e)
    order = {k: i for i, k in enumerate(by_key)}
    out = [Trajectory(key=k, entries=v) for k, v in by_key.items()]
    out.sort(key=lambda t: order[t.key], reverse=True)
    return out


def stopped_working(project_id: str) -> list[Trajectory]:
    """Claims that held once and do not any more, worst first.

    Includes WEAKENED — "it held and now we cannot tell" IS a change from
    supported — but each trajectory carries its own status, so a reversal is
    never reported as an inconclusive re-test or the other way round.
    """
    order = {s: i for i, s in enumerate(NO_LONGER_HOLDING)}
    hits = [t for t in trajectories(project_id) if t.status in order]
    hits.sort(key=lambda t: order[t.status])
    return hits


def dead_ends(project_id: str) -> list[dict[str, Any]]:
    """What was tried and never worked, WITH the reason it failed.

    Deliberately excludes anything in `stopped_working`: a signal that never
    worked and a signal that stopped working call for opposite next moves, so
    they must not arrive in one list. An entry with no reason at all is still
    returned, saying so — a silent dead end is how the same thing gets retried
    in month five.
    """
    out = []
    for t in trajectories(project_id):
        if t.status not in (DEAD_END, INCONCLUSIVE):
            continue
        latest = t.latest
        out.append({
            "key": t.key,
            "claim": next((e.claim for e in reversed(t.entries) if e.claim), ""),
            "status": t.status,
            "verdict": latest.verdict if latest else "",
            "reason": t.reason or "no reason was recorded",
            "attempts": len(t.verdicts),
            "lastTriedAt": latest.at if latest else None,
            "runId": latest.run_id if latest else "",
        })
    return out


def open_questions(project_id: str) -> list[dict[str, Any]]:
    """Registered and never tested — the only honest "what next" there is.

    Not a template off the objective: a question is here because somebody wrote
    it down and no verdict has ever landed on its key. The moment one does, the
    question leaves this list by itself, because nothing here stores a status.
    """
    return [
        {"key": t.key, "question": next((e.claim for e in t.entries if e.claim), t.key),
         "registeredAt": t.entries[0].at if t.entries else None,
         "runId": t.entries[0].run_id if t.entries else ""}
        for t in trajectories(project_id)
        if t.status == NEVER_TESTED and any(e.kind == KIND_QUESTION for e in t.entries)
    ]


def retractions(project_id: str) -> list[dict[str, Any]]:
    """Every retraction, with the reason it gives and the run that filed it.

    `_live` filters retraction rows out of the trajectories, which is right —
    they are not verdicts — but it also made them unreachable through every
    public reader, so "dated and attributable" was true of the row and false of
    the product. A count is not attribution.
    """
    _, rows = _live(project_id)
    return [
        {"id": e.id, "at": e.at, "retracts": e.retracts, "key": e.key,
         "reason": e.reason, "runId": e.run_id, "claim": e.claim}
        for e in rows
    ]


def summary(project_id: str) -> dict[str, Any]:
    """Counts by status, for a caller that wants the shape without the rows."""
    live, retractions_ = _live(project_id)
    return _summary_of(project_id, live, retractions_)


def _summary_of(project_id: str, live: list[Entry],
                retracted: list[Entry]) -> dict[str, Any]:
    tr = _trajectories_of(live)
    counts: dict[str, int] = {}
    for t in tr:
        counts[t.status] = counts.get(t.status, 0) + 1
    return {
        "projectId": project_id,
        "claims": len(tr),
        "entries": len(live),
        "retracted": len(retracted),
        "since": live[0].at if live else None,
        "runs": len({e.run_id for e in live if e.run_id}),
        "byStatus": counts,
        # The reason and the author, not just a count: a retraction nobody can
        # read the reason for is a delete with extra steps.
        "retractions": [
            {"id": e.id, "at": e.at, "retracts": e.retracts, "key": e.key,
             "reason": e.reason, "runId": e.run_id}
            for e in retracted
        ],
    }


# ---------------------------------------------------------------------------
# Rendering, budgeted
# ---------------------------------------------------------------------------
def render_for_context(project_id: str, budget_tokens: Optional[int] = None) -> str:
    """The program block the chat route hands the model.

    Budgeted, because an unbudgeted durable block has already bricked this
    workspace once: 600 recorded facts rendered 41k tokens, every call was
    refused before it left the process, and "hi" came back as an error string
    (`memory.default_block_budget`). The ceiling is shared with the fact ledger
    for that reason.

    What gets dropped is CLAIMS, never the entries a status was derived from.
    Truncating the journal instead would change the answers: drop the March
    "supported" row and a relationship that STOPPED WORKING renders as one that
    never worked — the block would be lying, not merely short. Statuses are
    computed over the whole ledger, then the least important claims are left out
    and counted.
    """
    from app.engines.llm.budget import estimate_tokens
    from app.engines.memory import default_block_budget

    ceiling = default_block_budget() if budget_tokens is None else max(100, int(budget_tokens))
    # ONE scan. This used to call `trajectories` and then `summary`, which calls
    # `trajectories` and `_live` again: three full table scans plus per-row JSON
    # on every chat turn, on the event loop, measured at 2.4 s on a 5,000-entry
    # ledger — which is exactly the horizon this module exists to reach.
    live, retracted = _live(project_id)
    tr = _trajectories_of(live)
    if not tr:
        if retracted:
            # "Nothing was ever tested" and "everything tested here has been
            # retracted" are different answers, and only one of them is true.
            return _render([], _summary_of(project_id, live, retracted), 0)
        return (
            "THE RESEARCH PROGRAM (this workspace): nothing has been tested yet. "
            "There is no verdict history to draw on, so do not imply one."
        )

    ranked = _rank(tr)
    stats = _summary_of(project_id, live, retracted)

    def render(keep: int) -> str:
        return _render(ranked[:keep], stats, len(ranked) - keep)

    whole = render(len(ranked))
    if estimate_tokens(whole) <= ceiling:
        return whole
    # Binary search on how many claims fit, as `memory.render_block` does: one
    # at a time is seconds on a long program, on every chat turn.
    low, high = 0, len(ranked)
    while low < high:
        mid = (low + high + 1) // 2
        if estimate_tokens(render(mid)) <= ceiling:
            low = mid
        else:
            high = mid - 1
    return render(low)


#: Rendering order, worst first: what stopped working leads, because it is the
#: one thing a standing pipeline knows that nobody else does; what is merely
#: holding is last because it is also in the findings block. This tuple IS the
#: priority — there was a parallel `_SECTION_RANK` dict beside it whose sort was
#: a no-op (`rest` is already built by walking this tuple, and `sorted` is
#: stable), so flattening it to all-zeros changed nothing and no test could see
#: the difference. One ordering, in one place.
_SECTIONS = (
    ((REVERSED, STOPPED_WORKING), "STOPPED WORKING (held before, does not now — say so before "
                                  "citing any of these as current)"),
    ((WEAKENED,), "WEAKENED (held before; the latest test could not confirm it)"),
    ((CONTESTED,), "CONTESTED (the latest test supported it, but an earlier test REFUTED it — "
                   "re-testing on another sample does not clear a refutation; cite both or "
                   "neither)"),
    ((DEAD_END, INCONCLUSIVE), "DEAD ENDS (tried, did not work — do not propose these again "
                               "without a reason the earlier attempt did not have)"),
    ((NEVER_TESTED,), "OPEN (registered, never tested)"),
    ((HOLDING,), "HOLDING (latest test supported it, and no earlier test refuted it)"),
)


def _rank(tr: list[Trajectory]) -> list[Trajectory]:
    """Drop order for the block: one from every section FIRST, then by priority.

    Strict section priority alone is wrong, and it was measured wrong: on a
    ledger of 600 claims where most had reversed, a finding recorded this
    morning was ranked below six hundred stale reversals and never appeared —
    the block was newest-last, which is the opposite of what a block handed to a
    chat turn should be. `trajectories` is already newest-first, so taking one
    from each non-empty section before continuing guarantees the newest claim in
    every category survives any ceiling that fits more than a handful of lines,
    while STOPPED WORKING still leads.
    """
    sections: list[list[Trajectory]] = []
    for statuses, _ in _SECTIONS:
        rows = [t for t in tr if t.status in statuses]
        if rows:
            sections.append(rows)
    leaders = [rows.pop(0) for rows in sections]
    return leaders + [t for rows in sections for t in rows]


#: Per-field caps on the one line a claim gets. Both the key and the claim are
#: MODEL-authored, and neither was capped: a single 4,000-character claim (or a
#: 10k key) consumed the whole block, so the render kept a prefix of nothing and
#: 20 real claims were reported as "not shown". Honest, and useless. The reason
#: was already capped at 300 for the same reason.
_KEY_CHARS, _CLAIM_CHARS = 120, 240


def _cap(text: str, limit: int) -> str:
    flat = " ".join(str(text or "").split())
    return flat if len(flat) <= limit else flat[:limit] + "…"


def _line(t: Trajectory) -> str:
    latest, held, broke = t.latest, t.last_held, t.broke_at
    bits = [f"    - {_cap(t.key, _KEY_CHARS)}"]
    claim = next((e.claim for e in reversed(t.entries) if e.claim), "")
    if claim:
        bits.append(f": {_cap(claim, _CLAIM_CHARS)}")
    if t.status == CONTESTED and t.first_blocked is not None and latest is not None:
        # Never just the latest verdict. A refutation that a later run "cleared"
        # is precisely what must not disappear.
        blocked = t.first_blocked
        bits.append(f" — {blocked.standing_verdict or blocked.verdict} {blocked.at}"
                    f"{_effect(blocked)}, then supported {latest.at}{_effect(latest)}")
    elif held and broke:
        bits.append(f" — held {held.at}{_effect(held)}, {broke.verdict} {broke.at}{_effect(broke)}")
    elif latest:
        bits.append(f" — {latest.verdict} {latest.at}{_effect(latest)}")
    if len(t.verdicts) > 1:
        bits.append(f" ({len(t.verdicts)} attempts)")
    reason = " ".join((t.reason or "").split())
    if reason:
        # Flattened, and this is not cosmetic. A real adjudication reason on a
        # re-tested hypothesis is MULTI-LINE — `adjudicate` appends a
        # "SUPERSEDING TEST (attempt 6)" chain to it — and pasting that verbatim
        # tore the block's own headings apart when this was first run against
        # six months of verdicts. Anything reaching a prompt block with its own
        # line structure intact can also forge one.
        bits.append(f"\n        why: {reason[:300]}")
    return "".join(bits)


def _effect(e: Entry) -> str:
    if e.value is None:
        return ""
    measure = e.effect_measure or "effect"
    return f" [{measure} = {e.value:.4g}" + (f", n = {e.n}]" if e.n else "]")


def _render(kept: list[Trajectory], stats: dict[str, Any], unshown: int) -> str:
    since = stats.get("since") or "unknown"
    lines = [
        f"THE RESEARCH PROGRAM (this workspace: {stats['entries']} recorded verdict(s) on "
        f"{stats['claims']} claim(s) across {stats['runs']} run(s), since {since}). "
        "This is the verdict HISTORY, not the current run."
    ]
    for statuses, heading in _SECTIONS:
        rows = [t for t in kept if t.status in statuses]
        if not rows:
            continue
        lines.append(f"  {heading}:")
        lines.extend(_line(t) for t in rows)
    for row in (stats.get("retractions") or [])[:5]:
        lines.append(
            f"  (RETRACTED {row.get('at')}: {_cap(row.get('key') or '', _KEY_CHARS)} — "
            f"{_cap(row.get('reason') or 'no reason recorded', 300)}"
            + (f" [run {row['runId']}]" if row.get("runId") else "") + ")"
        )
    if stats.get("retracted"):
        lines.append(
            f"  ({stats['retracted']} entry(ies) have been retracted and are excluded above; "
            "the retraction is recorded, the original was not deleted)"
        )
    if unshown > 0:
        lines.append(
            f"  [{unshown} further claim(s) in this program are NOT shown — the ledger is "
            "larger than its share of the context. Say you cannot see all of it rather than "
            "answering as though this were the whole program.]"
        )
    return "\n".join(lines)
