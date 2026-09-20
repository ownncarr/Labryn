"""WHICH MODEL IS ANSWERING, WHAT IT CAN HOLD, AND WHAT CHANGED WHEN IT MOVED.

    The model never owns continuity. Labrynn owns continuity.

That sentence is the whole design and it is not a slogan: it is why this module
records a switch and recompiles rather than handing the new model the old one's
conversation. A user switches model mid-investigation because the credits ran
out, and the new model has to continue from the OBJECTIVE CONTRACT, the EVIDENCE
GRAPH and the OPEN OBLIGATIONS -- all of which Labrynn already persists -- and
NOT from the previous model's transcript, which Labrynn deliberately does not.

Why the transcript is the thing that must not travel
----------------------------------------------------
Every other block in a Labrynn prompt is rebuilt from the store on every turn:
the objective contract, the workspace state, the reading ledger, the attempt
ledger, the affordances, the handoff. HISTORY is the exception -- BUILDER-X4
listed it among the things that cannot be compiled from typed blocks, because
*"History turns are the model's own prose."* So a naive switch hands the new
model the old model's voice, its reasoning and its mistakes, in a window the new
model now has to pay for. `distill.py` turns older observations into resolvable
refs, and `handoff.py` re-derives where the investigation stands from the store.
Between them a switch has somewhere to continue FROM. This module is the event
that makes it happen, and the guard (`assert_no_transcript`) that makes the
absence of the transcript checkable rather than merely intended.

Why every field carries its source
----------------------------------
`prompt_compiler.ModelProfile.__post_init__` already refuses a bare value:
*"A profile field with no measurement behind it is a guess wearing a schema."*
The same `Measured` type is reused here rather than a second one, so a session
state cannot be built with a number nobody measured, and the fields nobody has
measured say so out loud instead of carrying a plausible default. In particular
`max_tools_per_turn` is absent from this type entirely -- it is REFUSED, not
unmeasured -- and `json_reliability` is carried with a flag saying it has zero
spread across the three measured models and therefore discriminates nothing.

Nothing here blocks
-------------------
A switch RECORDS and RECOMPILES. It does not change what a run decides, it does
not veto a target model, and it does not raise on a model the harness thinks is
too small -- `minimum_contract` already settled that argument: the provider is
the authority on its own limit and refusing on our own estimate rejects work
that would have succeeded. What a too-small target gets is a sentence with the
shortfall in tokens in it (`fits`), before a byte is sent.

The three places it DOES raise are harness defects, not research decisions:
the previous model's prose appearing in a post-switch prompt, a switch that
cannot be read back off the disk it was just written to, and a session field
constructed without a source. Each is a bug in this file's own contract, and a
silent one of those is exactly what "Labrynn owns continuity" would stop meaning.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import time
from dataclasses import dataclass
from typing import Any, Iterable, Optional

from app.config import state_path
from app.engines.prompt_compiler import Measured, minimum_contract, unmeasured

logger = logging.getLogger("labrynn.model_session")


class ContinuityError(RuntimeError):
    """The harness failed to own continuity. Always a defect, never a verdict.

    Raised for three things and nothing else: the previous model's transcript
    reaching a post-switch prompt, a switch that does not survive the write, and
    a session field with no source behind it. A research outcome never raises
    this -- a model that cannot hold the preamble is REPORTED (see `fits`).
    """


# ---------------------------------------------------------------------------
# WHY A SWITCH HAPPENED
#
# The user's own four, plus one for the case nobody spoke. `unstated` is not a
# fifth reason, it is the ABSENCE of one, kept separate for `files_written`'s
# reason: "nobody said" and "they said it was cost" are different facts, and a
# store that defaults the first to the second is a store that invents motives.
# ---------------------------------------------------------------------------
CREDITS = "credits"
COST = "cost"
USER_CHOICE = "user_choice"
PROVIDER_ISSUE = "provider_issue"
UNSTATED = "unstated"
REASONS = (CREDITS, COST, USER_CHOICE, PROVIDER_ISSUE, UNSTATED)


def _reason(raw: Any) -> str:
    """A stated reason, or `unstated`. Never a guess and never free text."""
    text = str(raw or "").strip().lower().replace(" ", "_").replace("-", "_")
    return text if text in REASONS else UNSTATED


# ---------------------------------------------------------------------------
# THE STATE
# ---------------------------------------------------------------------------
#: Fields that must be a `Measured`. Same shape and same enforcement as
#: `prompt_compiler._MEASURED_FIELDS`, and the same argument: a field that can
#: be set to a bare number is a field that will be.
_MEASURED_FIELDS = (
    "context_window", "safe_input_budget", "max_output_tokens", "tool_support",
    "json_reliability", "cost_tier", "prompt_profile", "observed_failures",
)

#: Measured and USELESS FOR CHOOSING, which is a third state beside measured and
#: unmeasured and is reported as one. `json_reliability` is 1.0 for all three
#: models BUILD_EVAL measured (`schemaF` 0% for every one of them). It is
#: carried because somebody will otherwise re-measure it hoping for a spread,
#: and it is flagged because a switch decision justified by it would be
#: justified by a constant.
ZERO_SPREAD = ("json_reliability",)

#: REFUSED, not merely absent. `max_tools_per_turn` has a measurement and the
#: measurement is a refusal: BUILD_ROUTER put the router right 42.9% of the time
#: and overruling 57.1%, and with structured output a wrongly narrowed set
#: cannot be recovered from inside the turn. It is named here so that adding the
#: field later is a decision somebody has to argue with rather than an omission
#: they think they are fixing.
REFUSED_FIELDS = {
    "max_tools_per_turn":
        "refused: narrowing the offered set is unrecoverable inside a turn; "
        "BUILD_ROUTER: router right 42.9%, would have overruled 57.1%",
}


@dataclass(frozen=True)
class ModelSessionState:
    """What this run is talking to, with the source of every number beside it.

    `provider` and `model` are plain strings: they are IDENTITY, not a
    measurement, and wrapping an identity in a `Measured` would invite the
    reading that the model's own name is a thing somebody estimated.

    Everything else is a `Measured`, and `__post_init__` refuses anything that
    is not -- the same refusal `ModelProfile` already makes, reusing the same
    type rather than growing a second one.
    """

    provider: str
    model: str
    #: `provider/model@endpoint` -- the SAME key the observed-window store uses
    #: (`capabilities._window_key`). One key space, because an endpoint is part
    #: of a model's identity: `openai/gpt-4o` can be api.openai.com at 128k and
    #: a self-hosted gateway at 16k inside one deployment, and a session that
    #: keyed on (provider, model) would call that switch no switch at all.
    key: str
    context_window: Measured
    #: THE LEARNED BOUND, not the advertised one. `capabilities.ObservedWindow
    #: .safe_input_budget` -- the largest prompt there is positive evidence for.
    #: UNMEASURED until this endpoint has actually accepted or refused one,
    #: which is the honest state for a model nobody has sent anything to.
    safe_input_budget: Measured
    max_output_tokens: Measured
    tool_support: Measured
    json_reliability: Measured
    cost_tier: Measured
    prompt_profile: Measured
    observed_failures: Measured
    observed_at: float = 0.0

    def __post_init__(self) -> None:
        for name in _MEASURED_FIELDS:
            value = getattr(self, name)
            if not isinstance(value, Measured):
                raise ContinuityError(
                    f"{name} must be a Measured carrying its source, not {value!r}. "
                    "A session field with no source behind it is a guess wearing a schema."
                )

    # -- reading ---------------------------------------------------------
    def unmeasured_fields(self) -> list[str]:
        return [n for n in _MEASURED_FIELDS if not getattr(self, n).is_measured]

    @property
    def planning_window(self) -> int:
        """The number a budget plans against: `detect_window`'s answer, unchanged.

        THIS USED TO PREFER `safe_input_budget` AND THAT WAS WRONG. Caught by a
        real call rather than by reading: a 7-token confirmation prompt to
        `openai/gpt-oss-120b` recorded `largest_accepted_prompt_tokens = 7`,
        `safe_input_budget` became 7, and this property dropped a 131,072-token
        model to a 7-token planning window -- which `fits` then reported as
        CANNOT_RUN, short by 11,830 tokens, about a model that runs fine.

        The mistake has a name in BUILD_WINDOW PART 3: **the shrink is a CEILING
        and the grow is a FLOOR, and they are not symmetric operations on one
        number.** With no refusal on record, `safe_input_budget` IS the largest
        accepted prompt -- a floor, evidence that at least that much fits and
        evidence of nothing above it. Using a floor as a ceiling turns one small
        successful call into a permanent downgrade.

        And the deeper error was writing a second resolver at all.
        `clamp_to_observed` already applies both bounds in the right direction
        (`max(candidate, accepted)` then `min(candidate, rejected - 1)`), and
        `detect_window` already calls it, so `context_window` is the learned
        bound ALREADY APPLIED. A second opinion here could only ever disagree
        with the first, which is this codebase's most expensive habit and is why
        it disagreed within one real call of being written.

        `safe_input_budget` is still carried, and is still the learned bound the
        ask names -- it is reported, and it reaches a planning decision through
        `detect_window`, never around it.
        """
        window = self.context_window.value
        return window if isinstance(window, int) and window > 0 else 0

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"provider": self.provider, "model": self.model,
                               "key": self.key, "observedAt": self.observed_at}
        for name in _MEASURED_FIELDS:
            m: Measured = getattr(self, name)
            out[name] = {"value": m.value, "source": m.source,
                         "measured": m.is_measured}
        out["zeroSpread"] = list(ZERO_SPREAD)
        out["refused"] = dict(REFUSED_FIELDS)
        return out

    def describe(self) -> str:
        """One block of text a human can read, with no field silently absent."""
        lines = [f"MODEL SESSION {self.key}"]
        for name in _MEASURED_FIELDS:
            m: Measured = getattr(self, name)
            if not m.is_measured:
                lines.append(f"  {name}: UNMEASURED -- {m.value}")
            elif name in ZERO_SPREAD:
                lines.append(
                    f"  {name}: {m.value} [ZERO SPREAD ACROSS THE MEASURED MODELS -- "
                    f"discriminates nothing] (source: {m.source})")
            else:
                lines.append(f"  {name}: {m.value} (source: {m.source})")
        for name, why in REFUSED_FIELDS.items():
            lines.append(f"  {name}: REFUSED -- {why}")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# DERIVATION — every field from the engine that already owns it
# ---------------------------------------------------------------------------
def _caps(provider: str, model: str):
    from app.engines.llm.capabilities import capabilities_for

    return capabilities_for(provider, model)


def _observed(provider: str, model: str):
    from app.engines.llm.capabilities import observed_window

    try:
        return observed_window(provider, model)
    except Exception:  # pragma: no cover - a lookup must never fail a run
        logger.debug("observed window lookup failed for %s/%s", provider, model, exc_info=True)
        return None


def _cost_tier(model: str) -> Measured:
    """Where this model sits among the ones BUILD_EVAL priced. 1 is cheapest.

    A RANK OVER MEASURED NUMBERS, not a new measurement and not a bucket
    somebody chose. `cost_per_run_usd` is measured for exactly three models; for
    any other id the honest answer is that nobody has priced it, and inventing a
    tier from a name is the `if "gpt-4" in model` anti-pattern with a price tag.
    """
    from app.engines.prompt_compiler import PROFILES

    priced = sorted(
        ((p.cost_per_run_usd.value, name) for name, p in PROFILES.items()
         if p.cost_per_run_usd.is_measured),
    )
    for rank, (usd, name) in enumerate(priced, start=1):
        if name == model:
            return Measured(
                f"{rank} of {len(priced)} priced ({usd} usd/run)",
                PROFILES[name].cost_per_run_usd.source,
            )
    return unmeasured(
        f"cost_per_run_usd is measured for {len(priced)} models and this is not one")


def named_window(provider: str, model: str, *, llm: Any = None) -> tuple[int, str]:
    """This NAMED model's window and where the number came from.

    `detect_window` answers for the ACTIVE model -- `active_window_tokens` asks
    `describe_active_model()`, which reports what `get_llm` last CONSTRUCTED in
    this process. That is the right question for a run that never switched and
    the wrong one here, twice over:

      * before the first provider call `describe_active_model()` reports
        provider "none", so a run pointed at a 131,072-token model was told
        32,000 until a call landed. MEASURED: `describe_model("openrouter",
        "openai/gpt-oss-20b")` in a fresh process returned `32000 (conservative
        default)` while the board held 131,072 for that id.
      * after a switch the process's active model is the model being switched
        AWAY FROM, so the answer describes the wrong end of the change.

    So layer 1 is used as `detect_window` documents it -- "a caller holding a
    configured client is the authority on that client" -- and where no client
    carries a window, the named model's own catalogue row is read and clamped by
    what THAT endpoint has accepted and refused. Both halves are
    `llm.capabilities`' own functions; the order (`max` then `min`) lives in
    `clamp_to_observed` and is not repeated here.

    Falls back to `detect_window` when the id is unknown, so nothing loses the
    conservative default it had before.
    """
    from app.engines.context_engine import detect_window

    for attr in ("max_input_tokens", "context_window", "max_context_tokens", "n_ctx"):
        value = getattr(llm, attr, None)
        if isinstance(value, int) and value > 0:
            return value, f"llm.{attr}"
    try:
        from app.engines import llm_factory
        from app.engines.llm.capabilities import clamp_to_observed

        window = llm_factory._window_for(provider, model)
        if window:
            clamped, why = clamp_to_observed(
                window, f"catalogue row for {provider}/{model}")
            return int(clamped or window), why
    except Exception:  # pragma: no cover - budgeting must never raise
        logger.debug("named window lookup failed for %s/%s", provider, model, exc_info=True)
    return detect_window(llm)


def describe_model(
    provider: str,
    model: str,
    *,
    llm: Any = None,
    prompt_profile: str = "",
    profile_source: str = "",
) -> ModelSessionState:
    """Build the session state for one model, naming where each number came from.

    The window comes from `named_window`, not from `detect_window` directly:
    this function is asked about a MODEL BY NAME, and `detect_window` answers
    about the process's active one. See `named_window` for the two measured ways
    those disagree.
    """
    from app.engines.llm.capabilities import _window_key, _endpoint_id
    from app.engines.prompt_compiler import profile_for

    caps = _caps(provider, model)
    window, why = named_window(provider, model, llm=llm)
    seen = _observed(provider, model)

    if seen is not None and seen.safe_input_budget:
        budget = Measured(
            seen.safe_input_budget,
            f"observed on {seen.source}: largest accepted "
            f"{seen.largest_accepted_prompt_tokens}, smallest rejected "
            f"{seen.smallest_rejected_prompt_tokens}",
        )
    else:
        budget = unmeasured(
            "this endpoint has neither accepted nor refused a prompt yet; "
            "the catalogue window is all there is")

    out = caps.max_output_tokens
    max_out = (Measured(out, f"{caps.provenance} row for {provider}/{caps.model}")
               if isinstance(out, int) and out > 0
               else unmeasured(f"no max_output_tokens recorded for {provider}/{model}"))

    tools = caps.supports_tools
    tool_support = (Measured(tools, f"{caps.provenance} row for {provider}/{caps.model}")
                    if tools is not None
                    else unmeasured("tri-state UNKNOWN: the first real call is the probe"))

    # The features a provider rejection has already demoted. READ THROUGH
    # `capabilities_for`, which is the one place that applies the observed
    # cache over the registry; re-reading the JSON here would be a second copy
    # walking fewer steps, which is this codebase's most expensive habit.
    failed = sorted(
        name for name in (
            "supports_response_schema", "supports_tools", "supports_json_mode",
            "supports_vision", "supports_streaming", "supports_prompt_caching")
        if getattr(caps, name) is False
    )
    if seen is not None and seen.smallest_rejected_prompt_tokens:
        failed.append(
            f"prompt of {seen.smallest_rejected_prompt_tokens} tokens was refused as too long")
    observed_failures = Measured(
        failed, f"observed capability cache + observed window store ({caps.provenance})")

    return ModelSessionState(
        provider=provider,
        model=model,
        key=_window_key(provider, model, _endpoint_id(provider)),
        context_window=Measured(window, why),
        safe_input_budget=budget,
        max_output_tokens=max_out,
        tool_support=tool_support,
        # Taken whole from the profile, source string included, rather than
        # re-stated here: the note that it was 0% for all three models is part
        # of the number and must not be separable from it.
        json_reliability=profile_for(model).json_reliability,
        cost_tier=_cost_tier(model),
        prompt_profile=(
            Measured(prompt_profile, profile_source or "selected by the caller")
            if prompt_profile
            else unmeasured("no prompt has been compiled yet, so no arm has run")),
        observed_failures=observed_failures,
        observed_at=time.time(),
    )


def for_llm(llm: Any, *, prompt_profile: str = "", profile_source: str = "") -> ModelSessionState:
    """The session state for the model a `LabrynnLLM` is pointed at.

    Resolves the provider the way `get_llm` would (`_resolve_provider`) rather
    than reading the PROCESS's active model, because a switch inside one run
    must not be reported as whatever the last constructed client happened to be.
    Falls back to the active model when the client names none, which is the
    ordinary case for a loop that never switched.
    """
    from app.engines import llm_factory

    model = str(getattr(llm, "model_name", "") or "")
    if not model:
        active = llm_factory.describe_active_model()
        return describe_model(
            str(active.get("provider") or "none"), str(active.get("model") or ""),
            llm=llm, prompt_profile=prompt_profile, profile_source=profile_source)
    try:
        provider = llm_factory._resolve_provider(model) or "none"
    except Exception:  # pragma: no cover - resolution must never fail a run
        provider = "none"
    return describe_model(provider, model, llm=llm,
                          prompt_profile=prompt_profile, profile_source=profile_source)


# ---------------------------------------------------------------------------
# CAN THE TARGET HOLD THE PREAMBLE? — reported, never raised
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class FitReport:
    """Whether a model can run this harness at all, and short by how much.

    `MinimumContract` already computes exactly this; this wraps it only to say
    WHICH number the arithmetic was done against, because a verdict taken
    against a learned bound and one taken against a catalogue row are different
    claims and a reader cannot tell them apart from the verdict alone.
    """

    key: str
    window_used: int
    window_source: str
    contract: Any

    @property
    def ok(self) -> bool:
        return bool(getattr(self.contract, "runs", False))

    @property
    def shortfall(self) -> int:
        return int(getattr(self.contract, "shortfall", 0) or 0)

    def report(self) -> str:
        return (f"{self.key}: {self.contract.report()} "
                f"[budgeted against {self.window_used:,} tokens, from {self.window_source}]")


def fits(state: ModelSessionState, reachable: Iterable[str]) -> FitReport:
    """Can this model hold the preamble, and if not, short by how many tokens?

    NEVER RAISES AND NEVER REFUSES A RUN. `minimum_contract` settled that: the
    provider is the authority on its own limit, and refusing work on our own
    estimate rejects runs that would have succeeded. What this buys is the
    sentence -- "short by 3,837 tokens" instead of a provider error that names
    none of it -- and the ask's own requirement that a switch to a model too
    small to hold the preamble SAYS SO with the number in it.
    """
    window = state.planning_window
    return FitReport(key=state.key, window_used=window,
                     window_source=state.context_window.source,
                     contract=minimum_contract(window, reachable))


# ---------------------------------------------------------------------------
# THE SWITCH EVENT, AND THE DURABLE RECORD
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SwitchEvent:
    """One model change: what it was, what it is, why, and under which packet."""

    at: float
    project_id: str
    run_id: str
    previous_key: str
    new_key: str
    reason: str
    #: The arm the NEW model compiles under. Recorded with the switch because a
    #: switch and a profile change arriving together are indistinguishable
    #: afterwards unless the switch says which packet it carried.
    prompt_profile: str
    #: The fit verdict for the new model, computed at switch time. Carried so a
    #: run that later dies of context length can be told apart from one that was
    #: warned about it before it started.
    verdict: str
    shortfall: int
    previous: Optional[dict[str, Any]] = None
    new: Optional[dict[str, Any]] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "at": self.at, "projectId": self.project_id, "runId": self.run_id,
            "previousKey": self.previous_key, "newKey": self.new_key,
            "reason": self.reason, "promptProfile": self.prompt_profile,
            "verdict": self.verdict, "shortfall": self.shortfall,
            "previous": self.previous, "new": self.new,
        }

    def report(self) -> str:
        line = (f"model switch: {self.previous_key} -> {self.new_key} "
                f"(reason: {self.reason}; profile: {self.prompt_profile or 'none yet'})")
        if self.shortfall:
            line += f"; TARGET IS SHORT BY {self.shortfall:,} TOKENS ({self.verdict})"
        return line


#: Read-modify-write over one JSON file, so two threads that both load and both
#: replace lose one of the two. `capabilities._WRITE_LOCK` carries the same
#: guard for the same reason, and the same limit applies: this does NOT cover
#: two Labrynn PROCESSES against one state directory. Nothing measured justifies
#: a lock file yet.
#: `ponytail: in-process lock only; a lock file or SQLite if two processes are
#: ever measured writing this.`
_WRITE_LOCK = threading.Lock()


def _path():
    # OUT OF THE WORKSPACE, which is the room the agent is standing in, for
    # `capabilities._observed_path`'s reason: the sandbox runs generated scripts
    # with cwd set there, so a file beside a project directory is reachable by
    # code the model wrote. A switch ledger the agent can edit is a switch
    # ledger that cannot be believed.
    return state_path("model_sessions.json")


def _load() -> dict[str, Any]:
    """Read the store. Never raises, never returns junk.

    Same discipline as the two capability stores, for the measured reason:
    guarding the JSON PARSE alone is not enough, because `[]`, `"garbage"` and
    `{"k": "broken"}` all parse and then blow up in the caller.
    """
    try:
        raw = json.loads(_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except Exception as e:
        logger.warning("Discarding unreadable model-session store: %s", e)
        return {}
    if not isinstance(raw, dict):
        logger.warning("Discarding model-session store: expected an object, got %s",
                       type(raw).__name__)
        return {}
    clean: dict[str, Any] = {}
    for project, entry in raw.items():
        if not isinstance(entry, dict):
            logger.warning("Dropping model-session entry %r: not an object", project)
            continue
        rows = entry.get("switches")
        clean[str(project)] = {
            "session": entry.get("session") if isinstance(entry.get("session"), dict) else None,
            "switches": [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else [],
        }
    return clean


def _write(data: dict[str, Any]) -> None:
    """Atomic replace. Raises -- see `record_switch` for why this one does."""
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def last_session(project_id: str) -> Optional[dict[str, Any]]:
    """The session state this project last ran under, as stored. None if never."""
    return (_load().get(str(project_id)) or {}).get("session")


def switches(project_id: str) -> list[dict[str, Any]]:
    """Every recorded switch for this project, oldest first."""
    return list((_load().get(str(project_id)) or {}).get("switches") or [])


def open_session(
    project_id: str,
    run_id: str,
    state: ModelSessionState,
    *,
    reason: str = "",
    reachable: Iterable[str] = (),
) -> Optional[SwitchEvent]:
    """Record which model this run is using, and the switch if the model moved.

    Called once per run. Returns the `SwitchEvent` when the key changed and
    `None` when it did not -- and `None` is the answer for the FIRST run on a
    project too, because opening a session is not switching away from one.

    THE DETECTION IS THE KEY, NOT THE CALLER'S SAY-SO. A user who runs the same
    project on a cheaper model tomorrow does not tell the harness they switched;
    the harness notices, because it wrote down what yesterday was. What the
    caller can add is the REASON, and where they do not say, `unstated` is
    recorded rather than a guess.
    """
    previous = last_session(project_id)
    previous_key = str((previous or {}).get("key") or "")
    if previous_key == state.key:
        _remember(project_id, state)
        return None
    if not previous_key:
        _remember(project_id, state)
        return None

    verdict = fits(state, reachable)
    event = SwitchEvent(
        at=time.time(), project_id=str(project_id), run_id=str(run_id),
        previous_key=previous_key, new_key=state.key, reason=_reason(reason),
        prompt_profile=str(state.prompt_profile.value or "")
        if state.prompt_profile.is_measured else "",
        verdict=str(verdict.contract.verdict), shortfall=verdict.shortfall,
        previous=previous, new=state.to_dict(),
    )
    record_switch(event)
    logger.warning("%s", event.report())
    return event


def _remember(project_id: str, state: ModelSessionState) -> None:
    """Persist the session WITHOUT a switch row. Never raises."""
    try:
        with _WRITE_LOCK:
            data = _load()
            entry = data.setdefault(str(project_id), {"session": None, "switches": []})
            entry["session"] = state.to_dict()
            _write(data)
    except Exception:  # pragma: no cover - remembering must never fail a run
        logger.warning("Could not persist the model session for %s", project_id, exc_info=True)


def record_switch(event: SwitchEvent) -> None:
    """Persist one switch AND READ IT BACK OFF THE DISK. Raises if it is not there.

    THE READ-BACK IS THE POINT, and it is the one place this module spends an
    extra file read. A switch is the event that licenses throwing away the
    previous model's transcript: if the record of it does not survive, the run
    has destroyed its own continuity and kept nothing in its place, and it will
    do so again on the next run with no sign that anything went wrong. An
    unwritable capability row costs one re-learn; an unwritable switch row costs
    the investigation. So this is the one durable write in the product that
    verifies itself, and a failure is a `ContinuityError` rather than a warning.

    It is cheap because a switch is rare: one extra read per model change, not
    per turn and not per call.
    """
    with _WRITE_LOCK:
        data = _load()
        entry = data.setdefault(event.project_id, {"session": None, "switches": []})
        entry.setdefault("switches", []).append(event.to_dict())
        entry["session"] = event.new
        try:
            _write(data)
        except Exception as e:
            raise ContinuityError(
                f"the model switch {event.previous_key} -> {event.new_key} could not be "
                f"persisted ({e}). The previous model's context is about to be dropped and "
                "nothing durable records why; refusing to continue silently."
            ) from e

    back = _load().get(event.project_id) or {}
    rows = back.get("switches") or []
    if not rows or rows[-1].get("newKey") != event.new_key:
        raise ContinuityError(
            f"the model switch {event.previous_key} -> {event.new_key} was written to "
            f"{_path()} and did not read back. Durable state is the only thing carrying "
            "this investigation across the switch."
        )


# ---------------------------------------------------------------------------
# THE GUARD — the previous model's prose must not reach the new model
# ---------------------------------------------------------------------------
#: Shortest run of characters from a dropped turn that counts as the transcript
#: having survived. A turn header (`[step 4] profile_dataset`) is ~24 characters
#: and is HARNESS text that legitimately recurs, so the probe is taken from the
#: body and is long enough that a coincidence is not credible.
_PROBE_CHARS = 120


def transcript_probes(turns: Iterable[str]) -> tuple[str, ...]:
    """The fingerprints of dropped turns, for `assert_no_transcript`.

    A PREFIX OF THE BODY, not the whole turn: a turn that survived a switch
    would almost certainly arrive re-wrapped, truncated or demoted, and a guard
    that only catches a byte-identical copy catches the one case nobody would
    write. Turns too short to fingerprint are skipped rather than probed on
    their header, which every turn shares.
    """
    out: list[str] = []
    for turn in turns:
        text = " ".join(str(turn or "").split())
        # Past the `[step N] tool` header, which is the harness's own words.
        body = text.split("] ", 1)[-1]
        if len(body) >= _PROBE_CHARS:
            out.append(body[:_PROBE_CHARS])
    return tuple(out)


def assert_no_transcript(prompt_text: str, probes: Iterable[str]) -> None:
    """Raise if any dropped turn is still in the prompt. The loud break.

    "The model never owns continuity" is a claim that can be checked, and an
    unchecked claim in this codebase has a measured habit of being false: the
    prose is usually right and the code drifted. So the claim is checked once,
    on the first prompt built after a switch, against the actual bytes.

    Once per switch, not once per turn: the turns are gone from the loop's
    history by then, so a second check would be asking whether a list that no
    longer exists came back.
    """
    haystack = " ".join(str(prompt_text or "").split())
    for probe in probes:
        if probe and probe in haystack:
            raise ContinuityError(
                "the previous model's transcript reached the prompt built after a model "
                f"switch: {probe[:80]!r}... A switch recompiles from the run graph, the "
                "handoff and the distilled index -- never from the transcript of a context "
                "that belonged to another model."
            )


def demo() -> None:
    """Self-check: the three things this module must refuse.

    Runnable with `python -m app.engines.model_session`. No provider, no
    network, no store writes outside a temp directory.
    """
    import tempfile as _tf
    from pathlib import Path

    from app import config

    # 1. a field with no source is refused at construction
    try:
        ModelSessionState(
            provider="p", model="m", key="p/m@", context_window=131072,  # type: ignore[arg-type]
            safe_input_budget=unmeasured("x"), max_output_tokens=unmeasured("x"),
            tool_support=unmeasured("x"), json_reliability=unmeasured("x"),
            cost_tier=unmeasured("x"), prompt_profile=unmeasured("x"),
            observed_failures=unmeasured("x"))
        raise AssertionError("a bare value was accepted")
    except ContinuityError:
        pass

    # 2. the transcript guard fires on a body prefix, not on a header
    turn = "[step 4] profile_dataset\n" + ("the kiln log shows a soak of 1,204 minutes. " * 6)
    probes = transcript_probes([turn])
    assert probes, "a long turn produced no probe"
    assert_no_transcript("nothing of the sort", probes)
    try:
        assert_no_transcript(turn, probes)
        raise AssertionError("the transcript guard did not fire")
    except ContinuityError:
        pass

    # 3. a switch survives a write and is read back
    with _tf.TemporaryDirectory() as tmp:
        config.settings.WORKSPACE_ROOT = Path(tmp) / "ws"
        event = SwitchEvent(at=0.0, project_id="demo", run_id="r1",
                            previous_key="a/b@", new_key="c/d@", reason=CREDITS,
                            prompt_profile="", verdict="RUNS", shortfall=0)
        record_switch(event)
        assert switches("demo")[-1]["newKey"] == "c/d@"
        assert (last_session("demo") or {}) == {} or last_session("demo") is None
    print("model_session demo: 3 refusals hold")


if __name__ == "__main__":  # pragma: no cover
    demo()
