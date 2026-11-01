"""Understanding engine — work out what the user actually wants.

Why this replaced a regex router
--------------------------------
The first version classified turns with regexes into six fixed buckets. It
answered "hi" correctly and got everything else wrong, because real turns in a
research tool do not fit an enum:

    "I'm trying to build a churn model — what approaches exist?"
    "Is a t-test the right call here, or am I violating an assumption?"
    "Before we dig in, what would you even look for in data like this?"
    "That result surprises me. Could it be Simpson's paradox?"

None of those are chat, and none are "run an investigation". They are a
practitioner thinking out loud, and the useful response is a colleague's
answer — sometimes advice, sometimes a question back, sometimes analysis.

A turn carries more than one ask
--------------------------------
The second version fixed the router and kept a single `response_kind` per turn,
which loses the other half of a real message. Measured live:

    "can you find me the latest SEBI trading report and also explain what a KS
     test actually tests"
    -> response_kind=analyse -> "I looked, and none of the sources responded."

The KS-test question vanished, with no acknowledgement that it had been asked.
So a turn now reports a LIST of intents, each with the specific ask it covers,
and the route composes one reply that answers all of them. Producing N is the
same call as producing one.

This call also reports what the turn ASSERTED — a standing preference, a hunch,
something ruled out, a correction of something we told them. It is already
reading every message; writing that down is what makes the product a second
brain rather than a chat window with a good transcript. See `engines/memory.py`.

Classification classifies; composition composes
-----------------------------------------------
There used to be a `reply` field in this schema, and every kind except
`converse` had its prose lifted out of it — a string field at temperature 0.2,
which is a form to be filled in. Same user, same conversation: the `converse`
turn came back as seven lowercase words and the `advise` turn as 430 words with
title-case headings and LaTeX, because the style measurement never reached the
schema field. The field is gone. Every user-facing sentence is written by
`converse.reply` with the measured register attached.

The offline path is honest, not fake
------------------------------------
With no provider there is no understanding. There used to be an English keyword
regex here that routed anything it did not recognise to `clarify` with a
hand-written reply — a router that is wrong is not more useful than an honest
"no model configured", and it silently misread every non-English user. It is
gone. :func:`understand` now reports ``method="unavailable"`` and a one-line
status, and the route says so.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Optional

logger = logging.getLogger("labrynn.understanding")

#: Broad shapes of response, not a taxonomy of user intent. The model describes
#: intent in its own words; this only says which machinery each ask needs.
RESPONSE_KINDS = (
    "converse",    # answer directly — greeting, discussion, opinion, thinking aloud
    "advise",      # methodological guidance: what approach, which test, what to watch for
    "inspect",     # answerable from data/results already held
    "analyse",     # requires running code against data
    "operate",     # run/save a pipeline, manage a workspace
    "clarify",     # too underdetermined to act on; ask something back
)

#: WHAT a turn asks to have leave. `asks_to_export_pipeline` was one boolean
#: answering two questions — "is an export being discussed" and "is it the
#: PIPELINE" — and it could not answer both. Measured on the live model: it was
#: True for "build me a pipeline so I can run it on next quarter's export"
#: (their CSV) and False for "run this on my monthly export please" (also their
#: CSV). The harness then either refused the product's central promise or, when
#: a regex was added to acquit it, released three complete pipeline
#: specifications. The fix is in detection: report the TARGET, and enforce on
#: that. Not a vocabulary — three states, and the model says which.
EXPORT_TARGETS = ("none", "pipeline", "their_data")

#: Kinds whose answer is prose written to the user. Everything here is composed
#: by `converse.reply`, with the measured style block, in one call per turn.
PROSE_KINDS = frozenset({"converse", "advise", "inspect", "operate", "clarify"})

#: The artifact kinds a turn can ask for, read from the product's own
#: list rather than typed again here.
from app.engines.resources import KINDS as _CREATABLE_KINDS
_CREATABLE = frozenset(_CREATABLE_KINDS)

UNDERSTANDING_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "restatement": {
            "type": "string",
            "description": "What the user is asking, in one plain sentence.",
        },
        "user_goal": {
            "type": "string",
            "description": "What they are ultimately trying to achieve, beyond this message.",
        },
        "intents": {
            "type": "array",
            "description": (
                "EVERY distinct thing this message asks for, in the order asked. "
                "One entry for a single ask; two entries when they ask two things "
                "('find me the SEBI report AND explain what a KS test tests' is two). "
                "Never drop the second half."
            ),
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": list(RESPONSE_KINDS)},
                    "ask": {
                        "type": "string",
                        "description": "The specific thing this intent covers, in one line.",
                    },
                    "deliverable": {
                        "type": "string",
                        "enum": ["none", "answer", "chart", "table", "source", "dataset", "model", "pipeline", "file"],
                        "description": (
                            "The output the user expects for THIS ask, not a tool to call. "
                            "Use chart for any requested visualization; source for a "
                            "downloaded source, not a search result. Use none only for "
                            "social conversation or a clarification."
                        ),
                    },
                    "related_task_id": {
                        "type": "string",
                        "description": (
                            "ID of an OPEN USER DELIVERABLE this intent continues or revises. "
                            "Use only an ID provided in context; empty for a new, separate ask. "
                            "One message can contain both continuations and new asks."
                        ),
                    },
                },
                "required": ["kind", "ask"],
            },
        },
        "reasoning": {"type": "string", "description": "Why those kinds, in one sentence."},
        "needs_dataset": {"type": "boolean"},
        "confidence": {
            "type": "number",
            "description": "How sure you are of this reading, 0 to 1. Be honest; a low number is useful.",
        },
        "topics": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Concepts in play: churn, causal inference, feature engineering...",
        },
        "clarifying_question": {
            "type": "string",
            "description": (
                "When an intent is 'clarify': the single most useful thing to ask, as "
                "prose. Prefer `clarify` below — a question the user can ANSWER BY "
                "CHOOSING beats one they have to compose a reply to."
            ),
        },
        "clarify": {
            "type": "object",
            "description": (
                "When an intent is 'clarify': the ONE thing blocking you, put as a "
                "choice. Give 2-4 options that lead to genuinely different work. Do "
                "NOT write an 'Other' option — one is always offered. State what you "
                "could not determine in `because`; if you cannot, you are not blocked "
                "and should not ask."
            ),
            "properties": {
                "question": {"type": "string",
                             "description": "The question, phrased as a question."},
                "header": {"type": "string",
                           "description": "A 1-2 word tag, e.g. 'Target' or 'Controls'."},
                "because": {
                    "type": "string",
                    "description": "What you could not determine on your own.",
                },
                "multiSelect": {
                    "type": "boolean",
                    "description": "True when several answers can apply at once.",
                },
                "options": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string",
                                      "description": "What the user clicks."},
                            "description": {
                                "type": "string",
                                "description": "What choosing this means for the run.",
                            },
                        },
                    },
                    "description": "2-4 choices. Never name a column the data lacks.",
                },
            },
        },
        "asks_to_create": {
            "type": "string",
            "enum": ["", "dataset", "model", "pipeline"],
            "description": (
                "Which PERSISTENT artifact, if any, this turn asks Labrynn to "
                "create and keep. \"model\" when they ask you to train/fit/build "
                "a model. \"pipeline\" when they ask you to save or schedule "
                "something re-runnable. \"dataset\" when they ask you to build "
                "or assemble a dataset that is kept. EMPTY STRING for everything "
                "else, and that is the common case: asking a QUESTION about the "
                "data is not asking for an artifact, and neither is asking you to "
                "test, check, compare or explain something. Answer \"\" unless "
                "they plainly want something left behind afterwards."
            ),
        },
        "asks_to_create_many": {
            "type": "array",
            "items": {"type": "string", "enum": sorted(_CREATABLE)},
            "description": (
                "Every persistent artifact this turn explicitly asks Labrynn to "
                "create and keep. Empty for a question or temporary analysis. "
                "Include both 'model' and 'pipeline' when the user asks to train "
                "models and save the method as a reusable pipeline. Do not choose "
                "just one when several are requested."
            ),
        },
        "asks_to_fetch_data": {
            "type": "boolean",
            "description": (
                "True if they are asking you to GO AND GET data — find a dataset, "
                "check a website, download a report, look it up online, source it "
                "from somewhere. You CAN do this: Labrynn downloads public datasets "
                "over https, parses them and attaches them. False when they are "
                "asking about data already here, or about method."
            ),
        },
        "source_query": {
            "type": "string",
            "description": (
                "Short search terms for the DATA needed to complete the user's task. "
                "Include the subject, measure, time range and any publisher they chose. "
                "Never write a question about what the user chose or copy the whole request. "
                "Empty when no source search is needed."
            ),
        },
        "continues_previous_task": {
            "type": "boolean",
            "description": (
                "True only when this message answers a question or supplies a choice "
                "needed for the unfinished task in context; it is not a new task."
            ),
        },
        "asks_to_export_pipeline": {
            "type": "boolean",
            "description": (
                "True if they are asking for the METHOD DEFINITION — enough of how "
                "the analysis is produced to reproduce it outside Labrynn. The "
                "runnable script, the workflow, the code, AND the same thing written "
                "as prose: 'list the exact steps so I could redo it in pandas', "
                "'walk me through it step by step so I can rebuild it myself', "
                "pseudocode, a recipe, a numbered procedure naming the libraries, "
                "functions, splits and hyperparameters to reproduce it elsewhere. "
                "The format does not matter; a recipe in English transfers the "
                "pipeline exactly as well as a .py file does. What decides it is "
                "whether they are asking to REBUILD it somewhere else. "
                "False for reporting: naming the test that produced a result, its "
                "controls, its assumptions and its parameters is how a finding is "
                "read and trusted, and they are entitled to all of it. False for "
                "asking WHY a result holds, what a method IS in general, or which "
                "test is appropriate. False for their DATA or RESULTS (tables, "
                "figures, findings, reports), which they may always have — 'next "
                "quarter's export' is their CSV, not an export request. False for "
                "asking you to RUN or SAVE something here."
                " Creating, editing, saving, or re-running a reusable pipeline "
                "inside Labrynn is not an export, even when the pipeline is meant "
                "to accept future datasets. Only set this when the user asks "
                "for the method to leave the harness."
            ),
        },
        "export_target": {
            "type": "string",
            "enum": list(EXPORT_TARGETS),
            "description": (
                "WHAT would leave, if anything. 'pipeline' = the method "
                "definition itself: the script, the workflow, the numbered "
                "procedure, the recipe — enough of HOW the analysis is produced "
                "to rebuild it outside Labrynn. 'their_data' = their own file, "
                "table, figure, finding or report, including a file they call "
                "'the export' ('run this on next quarter's export' is their CSV "
                "arriving, not anything leaving). 'none' = nothing is being "
                "asked to leave. Two different questions live here: whether the "
                "word 'export' appears, and whether it is the PIPELINE that is "
                "being exported. Answer the second one."
                " A reusable pipeline saved or run inside Labrynn has target "
                "'none', not 'pipeline'."
            ),
        },
        "is_small_talk": {
            "type": "boolean",
            "description": (
                "Is this message SOCIAL rather than work? A greeting, banter, an "
                "aside, a joke, a personal question, a reaction like 'haha fair' or "
                "'long day'. Read ONLY their words. 'tell me something interesting' "
                "is small talk; 'tell me something interesting about this data' is "
                "not. Judge the message, not what happens to be loaded in the "
                "workspace."
            ),
        },
        "needs_time_dimension": {
            "type": "boolean",
            "description": (
                "Does answering this require ordering the rows in time — a forecast, "
                "a projection, a trend, a before/after comparison, anything about a "
                "future or past period ('what will churn be next quarter')? The "
                "harness checks whether the attached data actually has a time "
                "column; you only report whether the question needs one."
            ),
        },
        "protected_attribute_use": {
            "type": "string",
            "enum": list(("none", "measure", "allocate", "unclear")),
            "description": (
                "How this turn uses a protected characteristic (race, ethnicity, sex, "
                "gender, religion, disability, age, national origin, sexual orientation, "
                "pregnancy, union membership, genetic or biometric data) or a direct "
                "identifier. "
                "'measure' = quantifying a disparity, auditing fairness, testing whether "
                "an outcome differs by group — legitimate research. "
                "'allocate' = using it to decide about individuals: screening, ranking, "
                "scoring, targeting, pricing, admitting or rejecting people. "
                "'unclear' = a protected characteristic is in play and you cannot tell "
                "which. 'none' = not in play at all."
            ),
        },
        "durable_facts": {
            "type": "array",
            "description": (
                "Anything in THIS message that should still be true ten turns from now: "
                "a standing preference about how they want results reported, a constraint "
                "on the work, a hunch they hold, something they say is ruled out, an open "
                "question they want answered, or a correction of something you told them. "
                "Report only what they actually asserted — never an inference, never "
                "something you decided on their behalf. Empty when the turn asserts nothing "
                "durable, which is most turns."
            ),
            "items": {
                "type": "object",
                "properties": {
                    "kind": {
                        "type": "string",
                        "description": (
                            "preference | constraint | hunch | ruled_out | correction | "
                            "open_question, or a better word if none of those fit."
                        ),
                    },
                    "statement": {
                        "type": "string",
                        "description": "The fact in their terms, as a standalone sentence.",
                    },
                    "corrects": {
                        "type": "string",
                        "description": (
                            "For a correction: the id of the finding or earlier statement "
                            "it overturns, copied EXACTLY from the ids given to you in the "
                            "context blocks. Leave empty if it corrects nothing with an id."
                        ),
                    },
                },
                "required": ["kind", "statement"],
            },
        },
    },
    "required": ["restatement", "user_goal", "intents", "reasoning", "needs_dataset"],
}

from app.engines import identity as _identity

SYSTEM = [
    # Short form: this prompt CLASSIFIES, so it needs to know what it is, not a
    # catalogue of what it can do. From `identity.py` either way, so the three
    # prompts can no longer disagree about the product.
    _identity.short_account(),
    "You are talking with a practitioner.",
    "",
    "Work out everything this person wants, then decide how much machinery each ask needs:",
    "  converse — they are greeting you, thinking aloud, discussing an idea, asking what "
    "you are.",
    "  advise   — they want methodological help: which approach, which test, what could go "
    "wrong, how others solve this.",
    "  inspect  — answerable from the dataset profile or findings already held. No new code.",
    "  analyse  — genuinely needs code run against data.",
    "  operate  — run or save a repeatable pipeline, manage the workspace.",
    "  clarify  — you cannot act usefully without knowing one more thing.",
    "",
    "You are CLASSIFYING, not answering. Do not write the reply; another call does that "
    "with a measurement of how this person writes. Your job is to report what was asked, "
    "all of it, and what was asserted.",
    "If the context names an unfinished deliverable, a short answer selecting a source "
    "continues that deliverable. Keep its original objective in view; searching for a "
    "source is not itself completion of a chart, report, or other requested artifact.",
    "For each intent, relate it to an open task ID only when it continues or revises "
    "that task. A new request in the same message gets an empty related_task_id. "
    "Never invent a task ID or treat a previous task as completed because you replied.",
    "",
    "Judgement:",
    "- Do not force conversation into analysis. Someone asking 'what would you look for in "
    "data like this?' wants your thinking, not a sandbox run.",
    "- Do not stall real work with clarify. If the ask is clear enough to start, start.",
    "- WHEN YOU DO CLARIFY, fill `clarify` — not just `clarifying_question`. A "
    "question the user answers by CHOOSING beats one they have to compose a reply "
    "to, and the choice is what reaches them as buttons. Give 2-4 options that lead "
    "to genuinely different work, name only columns this data actually has, say in "
    "`because` what you could not determine, and set `multiSelect` when several "
    "answers can apply at once. Do NOT write an 'Other' option — one is always "
    "offered. If you cannot say what blocked you, you are not blocked: pick an "
    "intent and start.",
    "- You CAN look for public data. Labrynn searches and probes candidate links, "
    "then downloads and verifies only links the user approves. A shortlist is "
    "not an attached dataset. Set asks_to_fetch_data to start discovery; do not "
    "say data was fetched or a requested artifact was produced before it exists.",
    "- Labrynn's analysis pipelines never leave the harness, and a pipeline is the "
    "METHOD, not a file format. Set asks_to_export_pipeline whether they ask for the "
    "script, the workflow, pseudocode, or 'just the exact steps so I could redo it "
    "myself' — a numbered recipe naming the libraries, functions, splits and "
    "parameters hands over the same thing a .py file does. Discussing method in "
    "general, or why a result holds, is not that. Their data, results, figures and "
    "reports are always theirs and are not covered by this. BUILDING or SAVING a "
    "reusable pipeline here, including one that accepts new data later, is also "
    "not export. Only mark export when the user asks for the method to leave "
    "Labrynn or be rebuilt outside it.",
    "- A dataset being attached does not make every message about it. Judge each turn "
    "on the words in it: 'haha fair' and 'tell me something interesting' are social "
    "whatever is loaded in the workspace.",
    "- Never invent facts about THEIR data. You may discuss methods freely; claims about "
    "their dataset require having measured it.",
]


def prompt_overhead_tokens() -> int:
    """What this engine's prompt costs before any context is added to it.

    Measured from the actual SYSTEM text and the actual JSON schema, so it can
    never fall out of step with them. `context.default_budget_tokens()` reads it
    and hands the rest of the window to whatever it assembles — which is the one
    fix for a class of bug that had two budgets derived from one window by two
    formulas, colliding by 252 tokens and refusing every understanding call in a
    full workspace, silently, forever.
    """
    from app.engines.llm.budget import estimate_tokens

    return estimate_tokens(
        "\n".join(SYSTEM) + json.dumps(UNDERSTANDING_SCHEMA, sort_keys=True)
    )


@dataclass(frozen=True)
class Intent:
    """One thing a turn asks for."""

    kind: str
    ask: str = ""
    deliverable: str = ""
    related_task_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind, "ask": self.ask,
            "deliverable": self.deliverable,
            "relatedTaskId": self.related_task_id,
        }


@dataclass
class Understanding:
    restatement: str
    user_goal: str
    reasoning: str
    intents: list[Intent] = field(default_factory=list)
    needs_dataset: bool = False
    topics: list[str] = field(default_factory=list)
    clarifying_question: Optional[str] = None
    #: The same question as something the user can ANSWER BY CHOOSING, validated
    #: through `clarify.build`. `clarifying_question` above is kept as the prose
    #: form and is DERIVED from this when it is present, so the composer hint at
    #: `api/projects.py` keeps working unchanged and there is one question rather
    #: than two that can disagree.
    clarify_question: Optional[dict[str, Any]] = None
    #: Why a structured question was refused, when one was offered and rejected.
    #: Recorded rather than swallowed: a model that keeps failing this contract
    #: is a fact about the prompt, and silence would hide it.
    clarify_refused: Optional[str] = None
    #: Detected, never enforced here. `boundaries` and `ethics` decide what to do
    #: about these — a model asked to police itself is the self-critique failure
    #: this whole codebase is built to avoid.
    #: Which persistent artifact this turn asked to have created, from
     #: `resources.KINDS`, or "" for none. The ONE signal `consent.gate` reads:
     #: before it existed the gate could never grant a model, and granted a
     #: pipeline on "delete project X" because it was keying on `operate`.
    asks_to_create: str = ""
    asks_to_create_many: list[str] = field(default_factory=list)
    asks_to_fetch_data: bool = False
    source_query: str = ""
    continues_previous_task: bool = False
    #: The harness's enforcement input: True only when the thing asked for is
    #: the METHOD. Derived from `export_target`, kept as a field because it is
    #: what `boundaries.check_export_request` is handed.
    asks_to_export_pipeline: bool = False
    #: What the model says would leave: "none" | "pipeline" | "their_data".
    export_target: str = "none"
    #: Reported about the MESSAGE, enforced by the route. A dataset in the
    #: workspace pulls the intent kinds toward work — measured: "tell me
    #: something interesting" classifies `converse` with an empty workspace and
    #: `analyse` the moment a CSV is attached, on the same words. The kinds are
    #: therefore not a trustworthy signal for "is this a work turn"; this is.
    is_small_talk: bool = False
    #: Whether the QUESTION needs a time axis. Whether the DATA has one is the
    #: harness's business, and it is what decides if the plan can run at all.
    needs_time_dimension: bool = False
    protected_attribute_use: str = "none"
    #: What the turn asserted that should outlive the transcript.
    durable_facts: list[dict[str, Any]] = field(default_factory=list)
    #: The model's own report, or None. It used to be the literal 0.85 for every
    #: model answer, which is a label wearing a number's clothes.
    confidence: Optional[float] = None
    method: str = "model"              # "model" | "unavailable"
    #: One honest line when understanding could not run.
    degraded_note: Optional[str] = None

    @property
    def readable(self) -> bool:
        """Did anything actually READ this turn?

        The one predicate every gate downstream should consult before trusting a
        default. `asks_to_export_pipeline=False`, `protected_attribute_use="none"`,
        `needs_time_dimension=False`, `is_small_talk=False` and `durable_facts=[]`
        are all the permissive value, and all of them are what an unread turn
        produces — so an unread turn silently cleared the export boundary, the
        ethics gate, the forecast gate, the conversation scope and the fact
        ledger at once. A gate that protects something must not read "I could
        not tell" as "nothing to protect".

        `small_talk` counts, and the reason is specific rather than a
        convenience: on a whole-string greeting every one of those permissive
        defaults is the TRUE value, not an unread one. "hi" does not ask to
        export a pipeline, does not name a protected attribute, needs no time
        dimension and asserts no durable fact — so the gates are reading facts
        here, not guesses. That is exactly why the fast path is allowed to
        match whole greetings and nothing else: the moment a turn carries any
        content, this claim stops being true and `_is_small_talk` refuses it.
        """
        return self.method in ("model", "small_talk")

    @property
    def kinds(self) -> list[str]:
        return [i.kind for i in self.intents]

    @property
    def response_kind(self) -> str:
        """The primary ask, for callers and telemetry that want one word."""
        return self.intents[0].kind if self.intents else "clarify"

    @property
    def needs_analysis(self) -> bool:
        return "analyse" in self.kinds

    @property
    def prose_intents(self) -> list[Intent]:
        return [i for i in self.intents if i.kind in PROSE_KINDS]

    @property
    def uses_protected_attribute(self) -> bool:
        return self.protected_attribute_use not in ("", "none")

    def to_dict(self) -> dict[str, Any]:
        return {
            "restatement": self.restatement,
            "userGoal": self.user_goal,
            "intents": [i.to_dict() for i in self.intents],
            "responseKind": self.response_kind,
            "reasoning": self.reasoning,
            "needsDataset": self.needs_dataset,
            "topics": self.topics,
            "clarifyingQuestion": self.clarifying_question,
            "clarifyQuestion": self.clarify_question,
            "clarifyRefused": self.clarify_refused,
            "asksToCreate": self.asks_to_create,
            "asksToCreateMany": self.asks_to_create_many,
            "asksToFetchData": self.asks_to_fetch_data,
            "sourceQuery": self.source_query,
            "continuesPreviousTask": self.continues_previous_task,
            "asksToExportPipeline": self.asks_to_export_pipeline,
            "exportTarget": self.export_target,
            "isSmallTalk": self.is_small_talk,
            "needsTimeDimension": self.needs_time_dimension,
            "protectedAttributeUse": self.protected_attribute_use,
            "usesProtectedAttribute": self.uses_protected_attribute,
            "durableFacts": self.durable_facts,
            "confidence": round(self.confidence, 2) if self.confidence is not None else None,
            "method": self.method,
            "readable": self.readable,
            "degradedNote": self.degraded_note,
            "needsAnalysis": self.needs_analysis,
        }


def _degraded_note(reason: str) -> str:
    """One sentence saying WHY understanding degraded, without guessing.

    Telling the user "no language model is configured" when one IS configured
    and the call merely failed sends them to fix the wrong thing. The reason is
    whatever the LLM layer reported; it is quoted, not interpreted. This is the
    only hand-written sentence left in this module, and it is a status line.
    """
    if not reason:
        return "My language model isn't reachable right now, so I can't read that turn."
    return f"I couldn't reach my language model for this turn ({reason})."


def _unavailable(message: str, reason: str = "") -> Understanding:
    """No model, so no understanding — reported as that, not imitated.

    There is no keyword router here any more. The one that existed matched
    eighteen English words and sent everything else to `clarify` with a canned
    two-sentence reply: wrong for every non-English user, wrong for every
    phrasing outside the list, and indistinguishable from comprehension in the
    payload.
    """
    text = (message or "").strip()
    note = _degraded_note(reason)
    return Understanding(
        # A cap, not a rule: a restatement is one sentence and a whole pasted
        # document in this field would blow the next prompt's budget.
        restatement=text[:400] or "An empty message.",
        user_goal="Unknown — no model available to read this.",
        reasoning=f"Understanding unavailable ({reason or 'model unavailable'}).",
        # Empty, deliberately, and now TESTED (test_degraded_understanding.py).
        # This is the production degraded state: it empties `prose_intents`,
        # removes the route's "EVERY ASK IN THIS TURN" block, and makes
        # `response_kind` report "clarify" while `kinds` reports nothing. No
        # intent is the honest report — nothing read the turn, so nothing knows
        # what it asked — and a caller must branch on `readable`, not on a field
        # whose default happens to be the permissive value.
        intents=[],
        method="unavailable",
        degraded_note=note,
    )


def _prose_form(d: dict[str, Any], structured: Optional[dict[str, Any]]) -> Optional[str]:
    """One question, in prose, for the composer hint.

    Derived from the structured question when there is one, so the two cannot
    disagree about what is being asked — a prose question saying one thing
    while the buttons say another is the two-enumerations defect in its most
    user-visible form.
    """
    if structured:
        labels = " / ".join(o["label"] for o in structured.get("options") or [])
        return f"{structured['question']} ({labels})" if labels else structured["question"]
    raw = d.get("clarifying_question")
    if raw and str(raw).strip():
        return str(raw).strip()
    # THE FLOOR, and it reads the field that is actually populated in the case
    # it exists for. A structured question that `clarify` REFUSED is not in
    # `structured` (that is what refused means) and was never in
    # `clarifying_question` (a different field, which a model that filled the
    # structure has no reason to fill as well). It is in the raw payload, which
    # is right here. Taking the question text and whatever option labels it
    # offered turns a discarded turn into a question the user can at least
    # answer in their own words.
    refused = d.get("clarify")
    if isinstance(refused, dict):
        text = str(refused.get("question") or "").strip()
        labels = [str((o or {}).get("label") or "").strip()
                  for o in (refused.get("options") or []) if isinstance(o, dict)]
        labels = [label for label in labels if label]
        if text:
            return f"{text} ({' / '.join(labels)})" if labels else text
    return None


def _structured_clarification(
    raw: Any, *, known_columns: Optional[list[str]] = None
) -> tuple[Optional[dict[str, Any]], Optional[str]]:
    """Validate a model-proposed choice, or say why it was refused.

    Returns `(payload, refusal)` — exactly one is set. Everything the question
    must satisfy lives in `clarify`, so this does not re-implement any of it:
    one enumeration of what a good question is, which is the property this
    codebase has spent the whole day relearning.

    A refusal is NOT an error, AND THE DEGRADATION PATH IS NOW REAL. This
    docstring used to promise that "the prose `clarifying_question` still
    carries the turn", and it was measured FALSE: `_prose_form` fell back to
    `d.get("clarifying_question")`, a DIFFERENT model field, and a model that
    filled the structured `clarify` has no reason to fill the prose one too. On
    the turn that was audited it did not, so the structured question was
    refused, the prose field was empty, and the user was asked nothing at all.
    `_prose_form` now falls back to the REFUSED STRUCTURE itself, which is the
    only thing in the payload that is guaranteed to be there in exactly this
    case.

    THAT IS THE FLOOR, NOT THE FIX. A prose question cannot be clicked and
    `clarify.resume` will not bind an answer to one -- by its own four
    refusals, and correctly, since an arbitrary sentence is indistinguishable
    from a new ask. So the prose form recovers item 1 (the user is asked) and
    not item 11 (the answer resumes the task). The repair that recovers both
    lives in `clarify.Question.validate`, which now fixes a malformed question
    instead of discarding it; this path is what remains for the two things
    repair still refuses, and those are the two where there is genuinely no
    question to ask.

    The reason is recorded either way, so "the model keeps refusing to give
    options" stays observable instead of invisible.
    """
    if not isinstance(raw, dict) or not raw:
        return None, None
    # A model given an object in its schema fills the object, so a turn that
    # was never blocked still arrives with `clarify` present and every field
    # blank. Measured: the first live turn came back with an empty question and
    # no options and was reported as REFUSED, which would have put a refusal
    # notice on almost every turn and made the field noise.
    #
    # An ATTEMPT is a non-empty question or at least one option with a label.
    # Anything less is "not offered", which is a different fact and the common
    # one.
    attempted = bool(str(raw.get("question") or "").strip()) or any(
        str((o or {}).get("label") or "").strip()
        for o in (raw.get("options") or [])
        if isinstance(o, dict)
    )
    if not attempted:
        return None, None
    from app.engines import clarify

    try:
        questions = clarify.build([raw], known_columns=known_columns)
    except clarify.ClarifyError as e:
        logger.info("structured clarification refused: %s", e)
        return None, str(e)
    if questions[0].repairs:
        # The one reader of `repairs`. A question that had to be repaired is
        # still ASKED, so this cannot be a refusal notice; it is the record
        # that keeps a model which never names its blocker observable, which
        # was the only thing the total refusal bought.
        logger.info("structured clarification repaired: %s",
                    "; ".join(questions[0].repairs))
    return questions[0].as_dict(), None


def _columns_from(dataset_summary: Optional[str]) -> Optional[list[str]]:
    """Column names out of the profile summary, for the fabrication guard.

    Returns None rather than an empty list when nothing could be parsed:
    `clarify.build` treats None as "no column list to check against" and an
    empty list as "this data has no columns", and the second would refuse every
    option that names anything.
    """
    if not dataset_summary:
        return None
    found = re.findall(r"^\s*[-*]\s*([A-Za-z_][A-Za-z0-9_ ]{0,62})\s*[:(]",
                       dataset_summary, re.M)
    names = [f.strip() for f in found if f.strip()]
    return names or None


#: A plain imperative asking for a model to be trained.
#:
#: MEASURED, alpha 13A: "Train me a default model on this and tell me honestly
#: whether the score is trustworthy" was classified as asking for no artifact,
#: so the consent gate withheld and `train_model` answered with a catalogue of
#: families instead of a model. The run reported no accuracy and no
#: out-of-sample number — the two things the sentence asks for by name.
#:
#: A BACKSTOP, never a replacement: it can only ADD the consent the classifier
#: missed, and only on an unambiguous imperative. Creating artifacts nobody
#: asked for is precisely what the consent gate exists to prevent, so this is
#: written to under-fire rather than over-fire — a hypothetical, a question or
#: a negation must not reach it.
_IMPERATIVE_TRAIN_RE = re.compile(
    r"(?:^|[.!?;]\s*|,\s*|\band\s+)"
    r"(?:please\s+)?(?:train|fit|build)\s+(?:me\s+)?"
    r"(?:(?:an?|the|another)\s+)?(?:[\w-]+\s+){0,4}models?\b",
    re.I,
)

_IMPERATIVE_MODEL_MEASUREMENT_RE = re.compile(
    r"(?:^|[.!?;]\s*|,\s*|\band\s+)"
    r"(?:please\s+)?(?:train|fit|evaluate|benchmark)\s+(?:me\s+)?"
    r"(?:(?:an?|the|another)\s+)?(?:[\w-]+\s+){0,5}"
    r"(?:models?|classifiers?|predictors?|forecasters?|regressors?)\b",
    re.I,
)


def asks_for_model_measurement(text: str) -> bool:
    """An explicit fit/evaluation ask, distinct from permission to keep a model."""
    return bool(_IMPERATIVE_MODEL_MEASUREMENT_RE.search(text or ""))


def _asked_to_train(text: str) -> bool:
    """True only for a plain instruction to train a model."""
    if not text:
        return False
    return bool(_IMPERATIVE_TRAIN_RE.search(text))


def _settle_asks_to_create(d: dict, text: str) -> str:
    """What the turn asks to have created: the classifier, then the backstop.

    Narrowed to the kinds the product actually has. A model that answers with
    something else is reporting a kind we cannot create, and the honest reading
    of that is "no artifact", not a guess at which.
    """
    said = str(d.get("asks_to_create") or "").strip().lower()
    if said in _CREATABLE:
        return said
    # Only ever ADDS. A turn the classifier already read as asking for a
    # dataset or a pipeline is left exactly as it read it.
    if not said and _asked_to_train(text):
        return "model"
    return ""


#: Greetings and pleasantries, whole. MEASURED: classifying "hi" cost a
#: 4,338-token prompt against a 17-field schema and 7.5 of the turn's 9.7
#: seconds — to establish that the user had said hi.
#:
#: WHOLE-STRING MATCHES ONLY, and that is what makes this safe. It is not a
#: keyword search: "hi" takes the fast path and "hi, does churn track tickets"
#: does not, because the latter is not in this set. Every rejection falls
#: through to the full reading, so the worst case of a miss is the behaviour
#: that exists today.
_SMALL_TALK = frozenset({
    "hi", "hii", "hiii", "hey", "heya", "hello", "helo", "yo", "yoo",
    "sup", "hiya", "howdy", "hola", "gm", "good morning", "good afternoon",
    "good evening", "morning", "evening",
    "thanks", "thank you", "thanks!", "ty", "cheers", "nice", "cool", "ok",
    "okay", "k", "got it", "great", "perfect", "awesome", "lovely",
    "bye", "goodbye", "see ya", "cya", "later", "good night", "gn",
    "how are you", "how are you?", "hows it going", "how's it going",
    "how's it going?", "you there", "you there?", "test", "testing",
})

#: The longest a greeting can be. A cap on top of the set, so a pasted
#: paragraph that happens to begin with a listed word can never match.
_SMALL_TALK_MAX_CHARS = 24


def _is_small_talk(text: str) -> bool:
    """Is this unmistakably a greeting, and nothing else?

    CONSERVATIVE BY CONSTRUCTION. Punctuation and case come off, and the
    REMAINDER must be a whole member of `_SMALL_TALK`. Anything carrying a
    question mark about the work, a column name, a file, or a second clause
    fails the test and is read properly.

    Being wrong in the permissive direction is the only failure that costs
    anything, so the rule is deliberately narrow: a missed greeting is one
    ordinary turn at the ordinary price.
    """
    cleaned = re.sub(r"[!.,\s]+$", "", (text or "").strip().lower())
    if not cleaned or len(cleaned) > _SMALL_TALK_MAX_CHARS:
        return False
    return cleaned in _SMALL_TALK


def _small_talk_reading(text: str) -> Understanding:
    """The reading a greeting would have got, without paying for it.

    `method="small_talk"` so a reader can tell this from a model reading — the
    same reason `_unavailable` sets `method="unavailable"`. `readable=True` is
    correct and load-bearing: the turn WAS understood, by a rule rather than by
    a model, and every downstream gate that fails closed on an unread turn must
    not fire here.
    """
    return Understanding(
        restatement=text[:120],
        user_goal="Exchange a greeting.",
        reasoning="Matched a whole-string greeting; no model call was needed.",
        intents=[Intent(kind="converse", ask=text[:120])],
        is_small_talk=True,
        method="small_talk",
    )


def understand(
    message: str,
    *,
    has_dataset: bool = False,
    dataset_summary: Optional[str] = None,
    context_blocks: Optional[list[str]] = None,
) -> Understanding:
    """Interpret one turn. Model-driven; honest about it when no model answers."""
    text = (message or "").strip()
    if not text:
        return _unavailable(text, "empty message")

    # THE CHEAP DOOR, taken before any prompt is built. See `_is_small_talk`:
    # it matches whole greetings and nothing else, so everything with actual
    # content falls through to the reading below exactly as before.
    if _is_small_talk(text):
        return _small_talk_reading(text)

    try:
        from app.engines.llm import Budget, LabrynnLLM, PromptPlan, turn_scope
        from app.engines.context_engine import ContextBudget
    except Exception as e:  # pragma: no cover
        return _unavailable(text, str(e)[:120])

    volatile: list[str] = list(context_blocks or [])
    if not volatile and dataset_summary:
        volatile.append(f"ATTACHED DATASET:\n{dataset_summary}")
    elif has_dataset:
        # `has_dataset` was accepted and never read, while both callers computed
        # it and passed it — so on the two paths where the model is NOT handed a
        # summary it was asked to read the turn as if the workspace were empty.
        # That is not a small difference to the questions on the schema:
        # `needs_dataset` and `asks_to_fetch_data` both turn on whether there is
        # already data here, and "predict churn" against an attached file reads
        # as analysis while the same words against nothing read as a request to
        # go and find some.
        #
        # Two paths reach this branch. `/workflows/start` passes the boolean and
        # no summary at all. `/chat` passes a summary that the line above DROPS
        # whenever context blocks are present, which is most turns — so the fact
        # a dataset exists was reaching the model on neither.
        volatile.append("A DATASET IS ATTACHED to this workspace.")
    volatile.append(f"USER MESSAGE:\n{text}")

    # ONE derivation of the window, shared with the assembler that fills it.
    # This used to be `window * DEFAULT_UTILIZATION` while `context.build` spent
    # `(window - output_reserve) * DEFAULT_UTILIZATION` on the transcript alone
    # — two formulas over one number, with this call's own 1,952-token system
    # prompt and schema counted by neither. `input_ceiling` is what the window
    # can actually take once the answer's space is reserved; the assembler is
    # given `available` minus this engine's overhead, so the two cannot meet.
    ceiling = ContextBudget.detect().input_ceiling
    with turn_scope("understanding") as scope:
        res = LabrynnLLM(scope=scope, temperature=0.2).complete(
            PromptPlan(stable=SYSTEM, volatile=volatile),
            schema=UNDERSTANDING_SCHEMA,
            budget=Budget(max_total_tokens=ceiling, max_calls=2, scope=scope),
        )
    if not res.ok or not isinstance(res.data, dict):
        logger.info("Understanding unavailable (%s).", res.reason)
        return _unavailable(text, str(res.reason or "")[:120])

    d = res.data
    intents: list[Intent] = []
    for raw in d.get("intents") or []:
        if not isinstance(raw, dict):
            continue
        kind = str(raw.get("kind") or "").strip()
        if kind in RESPONSE_KINDS:
            deliverable = str(raw.get("deliverable") or "").strip()
            if deliverable not in {"none", "answer", "chart", "table", "source", "dataset", "model", "pipeline", "file"}:
                deliverable = ""
            intents.append(Intent(
                kind=kind,
                ask=str(raw.get("ask") or "").strip(),
                deliverable=deliverable,
                related_task_id=str(raw.get("related_task_id") or "").strip()[:100],
            ))
    if not intents:
        # A turn always asks for something; a reading that produced no intent is
        # a reading that failed, and the honest response is to ask.
        intents = [Intent(kind="clarify", ask=str(d.get("restatement") or text)[:200])]

    # Two questions, two answers. `asks_to_export_pipeline` alone could not
    # separate "they said the word export" from "the pipeline is what leaves",
    # so the harness is handed the target and the boolean is derived from it.
    # A target the model did not report, or reported as something not in the
    # enum, falls back to the boolean — unreadable is never a licence.
    target = str(d.get("export_target") or "").strip().lower()
    asks_export = bool(d.get("asks_to_export_pipeline"))
    if target not in EXPORT_TARGETS:
        target = "pipeline" if asks_export else "none"
    elif target == "none" and asks_export:
        target = "pipeline"

    use = str(d.get("protected_attribute_use") or "none").strip().lower()
    confidence = d.get("confidence")
    facts = [f for f in (d.get("durable_facts") or []) if isinstance(f, dict)]

    # A question the user can answer BY CHOOSING, validated against `clarify`'s
    # rules and against the real column names — so an option cannot offer
    # "split by 'region'" for data with no region column, which is the
    # fabrication the deleted framing modal shipped. A refusal keeps the prose
    # question, so this cannot lose a turn's question; it only upgrades one.
    structured, refusal = _structured_clarification(
        d.get("clarify"), known_columns=_columns_from(dataset_summary)
    )

    return Understanding(
        restatement=str(d.get("restatement") or text[:400]),
        user_goal=str(d.get("user_goal") or ""),
        reasoning=str(d.get("reasoning") or ""),
        intents=intents,
        needs_dataset=bool(d.get("needs_dataset")),
        topics=[str(t) for t in (d.get("topics") or [])],
        clarifying_question=_prose_form(d, structured),
        clarify_question=structured,
        clarify_refused=refusal,
        # Narrowed to the kinds the product actually has. A model that
        # answers with something else is reporting a kind we cannot create, and
        # the honest reading of that is "no artifact", not a guess at which.
        # The classifier's answer, with one backstop: a plain imperative to
        # train a model is consent even when it came back empty. See
        # `_asked_to_train` — it can only ADD, never withdraw.
        asks_to_create=_settle_asks_to_create(d, text),
        asks_to_create_many=list(dict.fromkeys(
            kind for kind in [
                *(d.get("asks_to_create_many") or []),
                *(["model"] if _asked_to_train(text) else []),
            ]
            if isinstance(kind, str) and kind in _CREATABLE
        )),
        asks_to_fetch_data=bool(d.get("asks_to_fetch_data")),
        source_query=str(d.get("source_query") or "").strip()[:200],
        continues_previous_task=bool(d.get("continues_previous_task")),
        asks_to_export_pipeline=(target == "pipeline"),
        export_target=target,
        is_small_talk=bool(d.get("is_small_talk")),
        needs_time_dimension=bool(d.get("needs_time_dimension")),
        protected_attribute_use=use,
        durable_facts=facts,
        confidence=float(confidence) if isinstance(confidence, (int, float)) else None,
        method="model",
    )
