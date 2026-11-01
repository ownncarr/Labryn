"""Did the user ASK for this, or did Labrynn decide to make it?

The rule this enforces, in the user's words: *"Dont LLM run ahead of the user,
do what the user asked for in terms of building dataset, model, pipeline, this
doesnt apply for hypothesis, test cases, testing, etc"*.

The line is between WORKING and LEAVING SOMETHING BEHIND
--------------------------------------------------------
Forming a hypothesis, pre-registering it, screening for leakage, profiling,
running a test, adjudicating, re-testing -- all autonomous, none gated. That is
how the agent thinks, and a product that asks permission to think is useless.

Writing a dataset, persisting a trained model, saving a pipeline is different:
those land in the workspace, appear in the user's resource lists, and imply a
commitment they never made. Measured on the live store: 30 of 31 pipelines were
auto-promoted from finished runs and exactly ONE was designed by a user. They
carry run objectives as names -- 'profile a large csv', '[KILL] Profile, screen
leakage, test discount_pct...', the same logistic-regression objective five
times -- so the shelf meant to deliver "design once, run repeatedly" is full of
near-duplicate junk.

It reads MEASURED FIELDS, never the prose
-----------------------------------------
This module asks `understanding` what it MEASURED about the turn. It does not
read `intent.ask`, which is a one-line paraphrase the summariser invented, and
it does not pattern-match words.

The first version did. It required the kind's literal noun plus a making verb
to appear in `intent.ask`, and measured against the real module that rule
refused `train a churn predictor on the uploaded csv`, `build me a classifier
for defaults`, `save these steps so they can be re-run each month`, `turn this
run into something re-runnable` and `fit a random forest and report accuracy`
-- and GRANTED `do NOT save this as a pipeline`, because 'save' is a making
verb and 'pipeline' is the noun. Six plain asks refused, the one refusal
granted. `understanding.py:77-85` already records the measured outcome of that
design for this exact question and says what to do instead: *"The fix is in
detection: report the TARGET, and enforce on that. Not a vocabulary."*

So each kind is decided by one field the model actually answered:

  dataset   `asks_to_fetch_data` -- a boolean the schema asks outright. True is
            an ask; False is only "not asking us to go and GET one", which says
            nothing about synthesis, so it is UNMEASURED rather than a refusal.
  pipeline  an intent of kind `operate`, which the classifier prompt defines as
            "run or save a repeatable pipeline, manage the workspace". The
            model's own enum answer, from a fixed list, not our reading of its
            prose.
  model     nothing in `UNDERSTANDING_SCHEMA` answers it. UNMEASURED.

Four answers, not two
---------------------
"They did not ask", "I could not read this turn" and "nothing here measures
that question" are three different facts, and collapsing them is how an unread
or unasked question silently clears a gate (see `Understanding.readable`, which
exists because that already happened to the export boundary and the ethics gate
at once). None of the three grants, and every one of them OFFERS -- a refusal
the user cannot act on is worse than the artefact it prevented.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Optional

# The kinds are NOT retyped here. `resources.py` is where this product decides
# what an artefact is, and a second list would drift from it the first time a
# fourth kind is added -- which is exactly the bug class this module is part of
# a campaign against. The names come along too, so a caller needs one import.
from app.engines.resources import KIND_DATASET, KIND_MODEL, KIND_PIPELINE, KINDS

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.engines.understanding import Understanding

__all__ = [
    "KIND_DATASET", "KIND_MODEL", "KIND_PIPELINE",
    "GATED_KINDS", "creates", "Consent", "Decision", "gate", "requires_consent",
]

#: Everything that PERSISTS needs an ask. Everything else is autonomous by
#: OMISSION rather than by an allow-list of thinking verbs -- a list of the ways
#: an agent is permitted to think would be wrong the day someone invents a new
#: one, and the failure mode would be the agent asking permission to form a
#: hypothesis. `requires_consent` is False for anything not named here.
GATED_KINDS: frozenset[str] = frozenset(KINDS)

#: The intent kind that reports a workspace OPERATION. `test_consent.py` fails
#: if this stops being one of `understanding.RESPONSE_KINDS`, because a filter
#: keyed off a kind nobody produces refuses every turn in silence.
OPERATE = "operate"


def creates() -> dict[str, str]:
    """Agent tool name -> the artefact kind invoking it leaves behind.

    DERIVED, not enumerated. The hand-written version of this table named
    `model_train` and not `data_transform`, which writes a dataset that
    `resources.py` indexes and puts on the user's resource list -- so the one
    table meant to say "this persists" was already missing a persisting
    capability on the day it was written.

    Two existing facts compose into it: `pipeline_engine._TOOL_TO_CAPABILITY`
    (the agent's tool names -> capability ids, the table promotion itself
    walks) and `Capability.persists` (declared beside the function that does
    the writing). Keyed by TOOL because a caller holding a decision holds the
    agent's tool name, not the capability id.

    `write_file` is absent because it is agent-native and maps to no
    capability -- it can write a dataset and is NOT gated here. Gating it means
    telling a report from a dataset at the moment of writing, which is
    `resources.py`'s job after the fact and a separate change.
    """
    from app.engines.capabilities import REGISTRY
    from app.engines.pipeline_engine import _TOOL_TO_CAPABILITY

    out: dict[str, str] = {}
    for tool, (capability_id, _args) in _TOOL_TO_CAPABILITY.items():
        cap = REGISTRY.get(capability_id)
        if cap is not None and cap.persists:
            out[tool] = cap.persists
    return out


class Consent(str, Enum):
    """Five answers, because four of them are not "yes"."""

    #: Not a persisting artefact. Hypotheses, tests, profiles, adjudications --
    #: the agent's own work, never gated.
    NOT_GATED = "not_gated"
    #: A field that answers this question said yes. Go.
    GRANTED = "granted"
    #: A field that answers this question said no. Offer.
    WITHHELD = "withheld"
    #: The turn was read, but nothing in the reading answers whether this kind
    #: was asked for. NOT "they did not ask" -- an unread question and an
    #: answered "no" are different, and a gate that reports the second for the
    #: first is guessing on the user's behalf and calling it a measurement.
    UNMEASURED = "unmeasured"
    #: Nothing read the turn at all, so nothing knows what it asked. Offer.
    UNREADABLE = "unreadable"


#: Why each non-granting answer was reached, as the first clause of the one
#: offer sentence. A table of clauses rather than three templates: the promise
#: ("say the word and I'll make it") is written once, so it cannot drift into
#: three versions that disagree about what the user can do next.
_BECAUSE: dict[Consent, str] = {
    Consent.UNREADABLE:
        "I couldn't read this turn well enough to tell whether you wanted a {kind} kept",
    Consent.UNMEASURED:
        "Nothing I can read from this turn says whether you wanted a {kind} kept",
    Consent.WITHHELD:
        "This turn didn't ask for a {kind}",
}


@dataclass(frozen=True)
class Decision:
    kind: str
    state: Consent
    #: What to SAY. Empty only when nothing was withheld and so there is nothing
    #: to offer. Every other state carries a sentence the user can say yes to,
    #: and `test_consent.py` fails if one ever comes back blank.
    offer: str = ""
    #: Why, for the log and for a caller that wants to explain itself.
    reason: str = ""
    #: The turn text that granted it, so a note can quote what was asked
    #: rather than merely asserting that something was.
    ask: str = ""

    @property
    def granted(self) -> bool:
        return self.state in (Consent.GRANTED, Consent.NOT_GATED)


def requires_consent(kind: str) -> bool:
    """Does leaving a `kind` behind need an explicit ask?"""
    return kind in GATED_KINDS


def _refuse(kind: str, state: Consent, subject: str, reason: str) -> Decision:
    """A non-granting answer, with the sentence that hands it back to the user.

    ONE template rather than a sentence per kind: a per-kind table is three
    copies of the same promise, and copies are what drift. `subject` is the
    caller's chance to name what it is holding ("the 6 steps of this run"), so
    the offer points at something real instead of at a category.
    """
    have = subject or "the work is here in this conversation"
    because = _BECAUSE[state].format(kind=kind)
    return Decision(
        kind, state,
        offer=(f"{because}, so I haven't created one -- {have}. "
               f"Say the word and I'll create the {kind}."),
        reason=reason,
    )


def gate(
    kind: str,
    understanding: Optional["Understanding"],
    *,
    subject: str = "",
) -> Decision:
    """May Labrynn leave a `kind` behind on this turn?

    `understanding` is the turn's :class:`Understanding`, or None where there is
    no turn at all. None is treated as unreadable rather than as permission: a
    caller holding real consent from somewhere else should not be asking.
    """
    if not requires_consent(kind):
        return Decision(kind, Consent.NOT_GATED,
                        reason=f"{kind} leaves nothing behind; the agent does not ask.")

    if understanding is None or not understanding.readable:
        return _refuse(kind, Consent.UNREADABLE, subject,
                       "Nothing read this turn, so whether it asked is unknown.")

    # ONE SIGNAL, asked of the model outright, for every gated kind.
    #
    # What this replaced, and why each was wrong:
    #   * KIND_MODEL fell through to UNMEASURED and could NEVER be granted.
    #     Measured: "train me a default model on this data" returned
    #     granted=False. Gating `train_model` on that would have refused every
    #     model the product can train.
    #   * KIND_PIPELINE keyed on an intent of kind `operate`, and the prompt
    #     defines `operate` as TWO things -- "run or save a repeatable pipeline,
    #     manage the workspace" -- so "delete project X" granted a pipeline
    #     save. One boolean answering two questions is the shape
    #     `understanding.py` itself records as measured-failed.
    #   * KIND_DATASET read `asks_to_fetch_data`, which reports ACQUISITION only
    #     and is silent about synthesis, so it refused half the cases it was
    #     asked about.
    #
    # `asks_to_create` is the model's own answer to the exact question this
    # gate asks, narrowed on parse to the kinds the product actually has.
    asked = (getattr(understanding, "asks_to_create", "") or "").strip().lower()
    asked_many = getattr(understanding, "asks_to_create_many", ()) or ()
    if asked == kind or kind in asked_many:
        return Decision(kind, Consent.GRANTED,
                        reason=f"The turn asked outright for a {kind} to be created.",
                        ask=understanding.restatement)

    # Acquisition lands a file exactly as synthesis does, so "go and find me
    # data on X" IS a dataset ask, and it has its own dedicated field.
    if kind == KIND_DATASET and getattr(understanding, "asks_to_fetch_data", False):
        return Decision(kind, Consent.GRANTED,
                        reason="The turn asked for data to be fetched.",
                        ask=understanding.restatement)

    return _refuse(kind, Consent.WITHHELD, subject,
                   f"This turn was read and did not ask for a {kind} to be kept "
                   f"(asks_to_create={asked or 'none'}).")
