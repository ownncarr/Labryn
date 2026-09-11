"""Per-pipeline run configuration: what a run is allowed to change.

The distinction this exists for
------------------------------
`docs/VISION.md` names two modes, and until now a pipeline had neither -- every
replay behaved the same way and quietly wrote into the knowledge layer:

* **STATELESS** ("replay"): answer this question again on data I choose now.
  The run produces outputs and a history row, and changes nothing the rest of
  the product reasons about. Nothing is learned. Running it twice leaves the
  product in the state it started in.
* **STANDING**: this pipeline maintains something. Its trained models are
  registered and scoreable, its results are part of what the harness knows, and
  downstream work depends on it staying current.

Those are different products, and the difference is not cosmetic: a replay run
in standing mode registers a fresh champion under the same name every time,
which is how "score with the model" silently starts meaning "score with
whatever last Tuesday's data produced".

The rule this module is built around
------------------------------------
**A setting that changes nothing is decoration, and decoration in a settings
page is a lie with a checkbox next to it.** So every field here is either
enforced somewhere real, or reported by :meth:`PipelineConfig.unenforced` as
having no effect yet. A configuration page must be able to grey out a switch it
cannot honour rather than offer it and drop it -- this codebase has already
shipped a chip that reported a policy nobody read, and a modal that announced
"Saved to this workspace" on a route that returned 405.

`unenforced()` is therefore part of the contract, not a debugging aid.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any, Optional

#: Nothing this run does outlives the run except its own outputs and history.
MODE_STATELESS = "stateless"
#: This pipeline maintains something the rest of the product depends on.
MODE_STANDING = "standing"
MODES = (MODE_STATELESS, MODE_STANDING)

ON_FAILURE = ("stop", "continue")
ON_DRIFT = ("refuse", "warn")

#: Settings whose value the runtime currently READS. Everything else is
#: accepted, stored and reported as not-yet-enforced -- accepting it is useful
#: (the intent is recorded and survives the wiring), pretending it works is not.
#:
#: Move a name in here ONLY together with the code that honours it, and the
#: test `test_every_enforced_setting_is_actually_read` greps for a reader.
ENFORCED: frozenset[str] = frozenset({
    "mode",
    "register_models",
})

#: Why each unenforced setting does nothing yet, so a UI can say so.
NOT_YET_REASONS: dict[str, str] = {
    "write_findings": (
        "a pipeline run does not file findings yet -- it writes its outputs and a "
        "history row. The setting is still VALIDATED against the mode, so it cannot "
        "be left in a state that contradicts a stateless pipeline"
    ),
    "on_failure": (
        "a run always stops at the first failed step, which is what 'stop' means, so "
        "the default is honoured and 'continue' is not implemented. A later step "
        "reading an earlier step's missing output is how a run reports success on "
        "nothing, which is why continuing is not a small change"
    ),
    "schedule": (
        "this STRING is recorded intent and nothing fires from it yet -- but a schedule "
        "that fires does now exist, and refusing it would be the worse lie. Put the "
        "pipeline on a schedule with POST /api/projects/{project_id}/pipelines/"
        "{pipeline_id}/schedule: that declares a SIGNAL over the pipeline, and the signal "
        "owns the cadence, the due clock, the interval floor and the one measured figure "
        "the schedule tracks. Deliberately not read from here -- a cadence stored in two "
        "places is a cadence that drifts, and a run whose result nobody records tells you "
        "it happened and nothing else"
    ),
    "on_schema_drift": (
        "a replay does not yet compare the new file's columns against the ones "
        "recorded at promotion, so this cannot be honoured. Until it is, a replay "
        "on a drifted file relies on each capability's own refusal"
    ),
    "keep_run_history": (
        "run history is never pruned yet, so this number is stored and not applied"
    ),
    "verdict_feedback": (
        "a relate node's measured verdict is not written back onto the graph edge "
        "yet, so verdicts must still be recorded explicitly"
    ),
    "refuse_on_stale_upstream": (
        "pipeline-to-pipeline composition is not wired, so there is no upstream to "
        "check. Signals already do propagate staleness"
    ),
    "notify_on_failure": (
        "there is no notification transport in the harness yet"
    ),
}


class ConfigError(ValueError):
    """A configuration would be invalid or self-contradictory, and why."""


@dataclass
class PipelineConfig:
    """What one pipeline is permitted to do when it runs."""

    #: The one setting a user is really choosing. Defaults to STATELESS because
    #: the safe default is the one that changes nothing: a pipeline promoted
    #: from an investigation should not start editing what the harness knows
    #: because nobody said otherwise.
    mode: str = MODE_STATELESS

    #: Register a trained champion in the models table so it is scoreable
    #: later. In stateless mode this is forced off -- otherwise every replay
    #: files a fresh champion under the same name and "score with the model"
    #: quietly comes to mean "score with whatever last week's data produced".
    register_models: bool = False

    #: File this run's results as findings, i.e. as things the harness knows.
    write_findings: bool = False

    #: What to do when a step fails. "stop" is the existing behaviour and the
    #: honest default: a later step reading an earlier step's missing output is
    #: how a run reports success on nothing.
    on_failure: str = "stop"

    # -- accepted, recorded, NOT yet enforced -------------------------------
    schedule: str = ""
    on_schema_drift: str = "refuse"
    keep_run_history: int = 50
    verdict_feedback: bool = False
    refuse_on_stale_upstream: bool = True
    notify_on_failure: bool = False

    note: str = ""

    # ------------------------------------------------------------------
    def validate(self) -> None:
        if self.mode not in MODES:
            raise ConfigError(
                f"{self.mode!r} is not a run mode. {MODE_STATELESS!r} changes nothing "
                f"outside the run; {MODE_STANDING!r} maintains something the rest of the "
                "product depends on."
            )
        if self.on_failure not in ON_FAILURE:
            raise ConfigError(f"on_failure must be one of {ON_FAILURE}")
        if self.on_schema_drift not in ON_DRIFT:
            raise ConfigError(f"on_schema_drift must be one of {ON_DRIFT}")
        if int(self.keep_run_history) < 1:
            raise ConfigError(
                "keep_run_history must be at least 1: a pipeline with no history cannot "
                "answer 'when did this last run?', which is the question a re-runnable "
                "pipeline exists to answer"
            )
        # The contradiction worth refusing rather than silently resolving. A
        # stateless run that registers models or files findings is not
        # stateless, and a user reading "stateless" would be misinformed about
        # the thing they most need to know.
        if self.mode == MODE_STATELESS:
            for name in ("register_models", "write_findings"):
                if getattr(self, name):
                    raise ConfigError(
                        f"{name} is on, but the mode is {MODE_STATELESS!r}. That is a "
                        "contradiction, not a preference: a run that files what it learned "
                        "is a standing run. Either switch the mode to "
                        f"{MODE_STANDING!r} or turn {name} off."
                    )

    def unenforced(self) -> list[dict[str, str]]:
        """Settings whose value the runtime does not read yet.

        Returned so a configuration page can mark them rather than offer a
        switch that does nothing. Only reports a field whose value DIFFERS from
        the default -- a default nobody chose is not a broken promise.
        """
        out: list[dict[str, str]] = []
        defaults = PipelineConfig()
        for f in fields(self):
            if f.name in ENFORCED or f.name == "note":
                continue
            if getattr(self, f.name) == getattr(defaults, f.name):
                continue
            out.append({
                "setting": f.name,
                "value": str(getattr(self, f.name)),
                "reason": NOT_YET_REASONS.get(f.name, "not read by the runtime yet"),
            })
        return out

    def describe(self) -> str:
        """The configuration as the user should hear it read back."""
        lines = [
            f"Run mode: {self.mode}",
            (
                "  Nothing this run does outlives it except its outputs and a history row."
                if self.mode == MODE_STATELESS else
                "  This pipeline maintains something: what it produces becomes part of "
                "what the harness knows."
            ),
            f"  Register trained models so they can score later: {'yes' if self.register_models else 'no'}",
            f"  File results as findings: {'yes' if self.write_findings else 'no'}",
            f"  On a failed step: {self.on_failure}",
        ]
        pending = self.unenforced()
        if pending:
            lines.append(
                "Set, but NOT yet honoured by the runtime — recorded so the intent "
                "survives, and listed so you are not told it is working:"
            )
            for item in pending:
                lines.append(f"  - {item['setting']} = {item['value']}: {item['reason']}")
        return "\n".join(lines)

    def as_dict(self) -> dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    @classmethod
    def from_dict(cls, raw: Optional[dict[str, Any]]) -> "PipelineConfig":
        """Build from stored JSON, ignoring keys this version does not know.

        A pipeline configured by a later build must not crash an earlier one,
        and an unknown key is not a reason to refuse to run something the user
        already approved.
        """
        if not raw:
            return cls()
        known = {f.name for f in fields(cls)}
        kwargs = {k: v for k, v in raw.items() if k in known}
        cfg = cls(**kwargs)
        return cfg


def effective(raw: Optional[dict[str, Any]]) -> PipelineConfig:
    """The config a run should obey.

    THE DEFAULT FOR AN UNCONFIGURED PIPELINE IS ITS EXISTING BEHAVIOUR, not the
    new safe default. Every pipeline already saved has no config row, and those
    pipelines already registered the champions they trained -- that is a
    permission they exercised, and `/saved-models` and every scoring flow
    depend on it. Defaulting them to stateless does not AVOID a retroactive
    change, it IS one in the restrictive direction: it makes a model the
    product produced unreachable through the product, which is precisely the
    defect `test_a_replay_registers_the_model_it_trains` exists to prevent.

    So absence means "behave as before", and STATELESS is what a user gets by
    CHOOSING it. Reported as standing because that is what those pipelines have
    in fact been doing; calling it stateless while it registers models would be
    the mislabelling this module was written to stop.

    The safe-default instinct was right for a NEW pipeline and wrong for an
    existing one, and `PipelineConfig()` still defaults to stateless, which is
    what a newly designed pipeline gets.
    """
    if not raw:
        return PipelineConfig(
            mode=MODE_STANDING,
            register_models=True,
            note=(
                "not configured — behaving as it did before pipelines had "
                "configuration, so the models it trains stay scoreable. Choose a "
                "mode to change that."
            ),
        )
    cfg = PipelineConfig.from_dict(raw)
    # Stored rows are not trusted to be self-consistent: a row written by a
    # build with different rules, or edited by hand, must not grant permissions
    # the current rules refuse. Resolve toward the SAFE side rather than raising
    # -- refusing to run a pipeline the user already approved because its
    # settings row disagrees with itself is the worse failure.
    if cfg.mode == MODE_STATELESS and (cfg.register_models or cfg.write_findings):
        cfg.register_models = False
        cfg.write_findings = False
    return cfg
