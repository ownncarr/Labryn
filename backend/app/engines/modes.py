"""Build mode and execute mode.

A workspace is in one of two modes.

**Build** is the default and is what Labrynn has always been: you talk to the
agent, and it profiles, reasons, writes code, trains, and edits the datasets,
models and pipelines the workspace holds.

**Execute** is a work bench. Every resource the workspace has produced is
listed, the user runs and tests them by hand, sets autorun and schedules — and
**the agent does not participate at all.**

That last clause is the whole reason this module exists rather than a boolean
in the UI. This codebase already has one guarantee of exactly that shape, and
it is not a guarantee: the composer is disabled during a run by
`ChatPanel.tsx:150,198,541` and nothing else, and the server accepts a chat
POST mid-run quite happily. A promise enforced only by a disabled button is a
promise the next client breaks by accident.

So the refusal lives at the route, and it is expressed against a fact the
capability registry already carries: every replayable capability declares
`requires.llm = False` (`capabilities.py:1045`). Execute mode admits exactly
those. A capability that needs a model is refused BY that declaration rather
than by a second list somebody has to remember to update — which is the
failure this codebase keeps paying for.
"""

from __future__ import annotations

from typing import Any, Optional

MODE_BUILD = "build"
MODE_EXECUTE = "execute"
MODES: tuple[str, ...] = (MODE_BUILD, MODE_EXECUTE)

#: What a workspace is in when nothing says otherwise. Build, because that is
#: what every existing workspace has been doing, and a migration must not
#: silently take a permission away from a workspace that already had it.
DEFAULT_MODE = MODE_BUILD


def normalise(raw: Any) -> str:
    """A stored or submitted mode, or the default.

    Unknown values resolve to the default rather than raising. A row written
    by a later build must not make a workspace unopenable, and the safe side
    here is the one that keeps working — `build` grants nothing that `execute`
    withholds except the agent, and the agent is refused explicitly below
    rather than implicitly by a mode string nobody recognises.
    """
    value = str(raw or "").strip().lower()
    return value if value in MODES else DEFAULT_MODE


def is_execute(raw: Any) -> bool:
    return normalise(raw) == MODE_EXECUTE


#: One sentence, used by every refusal, so the reason a thing is refused does
#: not depend on which route the user happened to hit.
REFUSAL = (
    "This workspace is in execute mode, where the agent does not take part. "
    "You can run, test and schedule anything it has already produced. Switch "
    "to build mode to talk to it again."
)


def refuse_if_execute(mode: Any, what: str) -> Optional[str]:
    """The refusal sentence for `what`, or None when it is permitted.

    Returns rather than raises so a caller can choose its status code — the
    chat route answers 409 (the workspace is in a state that forbids this),
    not 403 (you may not do this at all), because the user can change it and
    the difference matters to what the interface then offers them.
    """
    if not is_execute(mode):
        return None
    return f"{what} needs the agent. {REFUSAL}"


def capability_permitted(cap: Any) -> bool:
    """May execute mode invoke this capability?

    Asked of the capability's OWN declaration, never of a list kept here.
    `Requires.llm` is what the registry validates against and what
    `Environment.unmet` probes, so a capability that starts needing a model
    becomes refused here the moment its declaration changes — with no edit to
    this file and no chance of the two disagreeing.
    """
    requires = getattr(cap, "requires", None)
    return not bool(getattr(requires, "llm", False))
