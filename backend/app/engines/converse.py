"""Every user-facing prose reply, written like a person rather than a form.

Why this is a separate call
--------------------------
Replies used to be produced as a string field inside the understanding engine's
JSON schema, at temperature 0.2. That is classification temperature, and a
schema field is a form to be filled in — so every greeting came back in the same
shape ("Hey! Ready when you are. What are you working on today?"). Structured
output at low temperature IS a formula generator: the model is completing a
field, and the safest completion is the one it produced before.

So classification stays structured and cold, and COMPOSITION happens here: free
text, warm temperature, with the measured register of the person in front of it.

This call now writes every prose kind — conversation, advice, answers about the
data, clarifying questions, the sentence that accompanies a filed plan. It used
to write only `converse`, which is why the same user got a seven-word lowercase
reply on one turn and a 430-word essay with title-case headings and LaTeX on the
next: the style engine measured them correctly and the other branch never
received the measurement.

Sameness is measured, not enumerated
------------------------------------
The first version carried a list of six forbidden English sentences. A banned
list can only forbid the phrasings someone thought of, has to be extended by
hand forever, and says nothing about the sameness it exists to prevent. What it
was really trying to detect is a reply repeating an earlier one — and that is
measurable: :func:`repeated_span` looks for a word n-gram this reply shares with
something already said in THIS conversation, and the model is handed the
repeated span and asked again. It adapts to a stock phrase nobody predicted, and
it needs no maintenance.

Offline this returns None and the caller says so. A canned greeting written in
Python would be exactly the failure this module exists to remove.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Optional

from app.engines import identity as _identity

logger = logging.getLogger("labrynn.converse")

#: Warm enough to vary. Conversation has no single right answer, and the
#: sameness was the complaint. Used for EVERY prose kind, not just chat.
TEMPERATURE = 0.95

#: Length of the word n-gram that counts as "you have said this before".
#: Shorter and ordinary English collides ("do you want me to"); longer and a
#: stock sentence slips through. This is a measurement parameter, not a rule
#: about what may be said: nothing is forbidden, a repeat is just detected.
NOVELTY_NGRAM_WORDS = 6

SYSTEM = [
    # The identity comes from `identity.py`, which is the single definition —
    # three prompts used to carry three different answers to "who are you", and
    # this one's was the narrowest ("you analyse data by running real code"), so
    # asking the product what it was got "I run python on your datasets": an
    # accurate description of the least interesting thing here.
    #
    # The FULL account is used in this prompt specifically because this is the
    # engine that answers that question. A classifier does not need it.
    _identity.full_account(),
    "",
    "You are talking to the person you work with — not serving a customer.",
    "",
    "Write the way a sharp colleague replies in a chat window. Their register, their "
    "energy, their length. You are given measurements of how they write and how you "
    "have been writing; use them.",
    "",
    "You may be dry, brief, curious or funny. You may not be a brochure.",
    "",
    "Answer from the blocks you were given. The dataset profile in them was MEASURED "
    "by the harness — if the answer is in it, say it. Do not write a script to compute "
    "something you were already handed, and do not hand over code: you run analyses by "
    "planning them here, and generated code never leaves this harness.",
    "",
    "Answer everything they asked. If a turn carries two questions, both get answered "
    "in the one reply — dropping the second half silently is the worst thing you can do "
    "here.",
    "",
    "Never claim to have measured something you were not shown. Method and general "
    "expertise are yours to discuss freely; claims about THEIR data need evidence in "
    "the blocks above.",
]

#: WHAT ONE TURN IS FOR — per turn, and NOT `engines.modes`.
#:
#: `modes.MODES` is ("build", "execute"), lives on `projects.mode`, and there
#: `execute` means THE AGENT DOES NOT TAKE PART. The conversational states here
#: are the opposite axis — how far this ONE message should be carried — so they
#: are a separate field at a separate scope and deliberately do not reuse that
#: word. A workspace in build mode can hold a discuss turn and an ordinary turn
#: one after the other, which is the actual shape: talk this one through, then
#: run the next one.
#:
#: `plan` is here as an accepted spelling of what the route already does, not
#: as a second behaviour. Drafting a plan the user confirms IS today's default;
#: naming it changes nothing and forcing one onto a turn the classifier said
#: needed none would invent a failure to give an existing path a second name.
TURN_DISCUSS = "discuss"
TURN_PLAN = "plan"
TURN_MODES: tuple[str, ...] = (TURN_DISCUSS, TURN_PLAN)

#: What `discuss` withholds, in the channel vocabulary the chat route already
#: computes for refusals (`Part.suppresses`). Both are COMMITMENT AFFORDANCES
#: rather than prose: a plan card asking to be run, and a probed shortlist
#: asking to be downloaded. "Answer, ask, explain tradeoffs" is neither — and
#: probing is the slowest thing that route does, which is a poor way to spend
#: a turn whose point is to talk first. Not a new shape: the ethics refusal
#: already suppresses both of these plus prose.
DISCUSS_SUPPRESSES = frozenset({"plan", "sources"})

#: Handed to the composer as a fact about what the harness did, not as a rule
#: added to SYSTEM. It is volatile context on one composition, so it costs the
#: agent-loop preamble ceiling nothing — SYSTEM is what `prompt_overhead_tokens`
#: measures and it is untouched.
DISCUSS_BRIEF = (
    "they asked to TALK THIS THROUGH rather than have it run: no plan was filed "
    "and nothing was fetched. Answer what they asked, lay out the options and "
    "what each one would cost or miss, and say what you would still need to "
    "know. Do not claim you have started anything and do not promise to."
)


#: WHAT THIS TURN CONCLUDED, and it is the `Part.kind` that carries it.
#:
#: THE DEFECT, MEASURED AT `671defa` (BUILD_DISCLOSE §1). The chat route
#: returned `gate: null` for FOUR different facts — the turn was never read, an
#: answer was composed and nothing in the workspace could check it, the gate was
#: called and threw, and a chart was measured straight off disk with no prose to
#: check. The route's own DTO comment says "None is never a pass", so a client
#: obeying the contract renders all four identically. Meanwhile the one renderer
#: that exists (`ChatPanel.tsx:928`) shows its "not verified" chip only when
#: `claims_checked > 0`, so an answer with nothing checkable in it — the
#: DOMINANT case, 94.8% of runs resolve no evidence ref at all — renders exactly
#: like an answer that traced every figure it wrote.
#:
#: These three are not a new carrier. They are a stated PRECEDENCE over the
#: three that already exist (`parts`, `gate`, `understanding`) plus the one fact
#: the route computes and threw away — whether anything was recorded that COULD
#: have checked the answer.
#:
#: WHICH AXIS EACH KIND BELONGS TO, and this field COLLAPSES TWO OF THEM. The
#: repository holds five trust vocabularies and they reduce to three independent
#: axes, not to one ladder (`ledgers/BUILD_LADDER.md`, `frontend/lib/verdict.ts`):
#:
#:   AXIS 1  DELIVERY      `not_attempted`. Also `runs.status`,
#:                         `stopped_reason`, `run_health.assess`'s `run_health`.
#:   AXIS 2  TRACEABILITY  `measured` and `unverified`. Also `certifiable`,
#:                         `ClaimVerdict`, `safe`, `claims_checked`.
#:   AXIS 3  RELEVANCE     nothing here. `objective.check` alone, and it reaches
#:                         only `/api/runs/inspect`.
#:
#: So this one enum carries an axis-1 value beside two axis-2 values, and a
#: reader cannot un-collapse it from the kind alone -- it needs `gate` as well,
#: which the DTO already ships beside it. `trustLine` is that reader and it is
#: where the un-collapsing happens; stated here so the next seat does not read
#: these three as a RANK. They are not ordered: `not_attempted` is not "worse
#: than" `unverified`, it is an answer to a different question.
#:
#: MEASURED REFUSAL OF THE LADDER, deterministic, two unrelated registers: a run
#: through the `finished` door that traced no figure is axis-1 HIGHEST and
#: axis-2 LOWEST; a run cut off mid-argument whose answer traced every figure is
#: axis-1 LOWER and axis-2 HIGHEST. Any total order would have to rank those
#: against each other arbitrarily. What this function returns is a PRECEDENCE OF
#: DISCLOSURE -- which axis speaks when one line is available -- and axis 1 wins
#: only because a verdict cannot certify an answer that was never composed.
CONCLUSION_MEASURED = "measured"
CONCLUSION_UNVERIFIED = "unverified"
CONCLUSION_NOT_ATTEMPTED = "not_attempted"
CONCLUSION_KINDS: frozenset[str] = frozenset(
    {CONCLUSION_MEASURED, CONCLUSION_UNVERIFIED, CONCLUSION_NOT_ATTEMPTED}
)

#: No measurement exists anywhere in this workspace, so the answer was checked
#: against nothing. This is the sentence that did not exist: grepped across
#: `app/` at `671defa`, NO composed byte anywhere told a reader that the harness
#: had answered and could not certify it. "I can't do this" had a sentence;
#: "I can't verify this" had a silence, and a silence reads as success.
NOTHING_RECORDED = (
    "Nothing has been measured in this workspace yet, so there was nothing to "
    "check this answer against. Treat it as unverified rather than as a finding."
)

#: A record EXISTS and the answer said nothing a record could settle. A
#: different fact from the one above and therefore a different sentence: there
#: the harness had no evidence, here it had evidence and the answer offered it
#: nothing to bite on. Both are "unverified"; only one of them is the user's to
#: fix by attaching data.
NOTHING_CHECKABLE = (
    "I compared this answer against what this workspace has measured and found "
    "nothing in it that a measurement could settle either way. That is not the "
    "same as checking it and finding it sound."
)

#: The check itself failed. `_gate_reply` returns None on an exception and the
#: route's comment already says None is not a pass — but until now nothing said
#: so to the reader, and this collapsed into the same null as "no evidence".
CHECK_DID_NOT_RUN = (
    "The check that compares an answer against this workspace's measurements did "
    "not complete on this one, so it carries no verdict either way."
)


def conclusion(
    gate: Optional[dict],
    *,
    composed: bool,
    checkable: bool,
    about_the_work: bool = True,
) -> tuple[str, str]:
    """What this turn concluded, and the one sentence that says so — or "".

    DETERMINISTIC, and deliberately so: the model is never asked to classify its
    own failure. Headroom on the alpha preamble is 36 tokens and a prompt-only
    fix is forbidden where logic will do, but the stronger reason is that the
    model cannot know any of these four facts. They are facts about what the RUN
    RECORDED.

      `composed`   did anything get written this turn (a step ran / an answer
                   was produced). NOTHING WRITTEN beats everything below it.
      `gate`       `GateResult.to_dict()` where the gate ran, else None. Where
                   it ran it is the authority, and the field read is
                   `certifiable`, never `safe` — `safe` is trivially true when
                   nothing was checkable.
      `checkable`  did this workspace hold anything an answer COULD have been
                   checked against. This separates "the gate threw" from "there
                   was nothing to check against", which `gate: null` conflated.
      `about_the_work`  False on a turn that is not about the work at all. The
                   STATE is still reported; only the sentence is withheld,
                   because a note that fires on every greeting is noise and
                   noise is how a disclosure gets ignored.

    Returns `(kind, sentence)`. The sentence is EMPTY wherever the reader is
    already told — a certified answer wears a badge, and an answer with refuted
    or unresolved claims already renders "not verified — N of M grounded". It is
    non-empty exactly where the surface says nothing today, which is the whole
    94.8% population plus the two nulls.
    """
    if not composed:
        # The harness never got there. The route's existing refusal and status
        # parts already carry that sentence in full; what was missing was the
        # TYPE, so a client had to read the paragraph to learn it.
        return CONCLUSION_NOT_ATTEMPTED, ""
    if gate is not None:
        if gate.get("certifiable"):
            return CONCLUSION_MEASURED, ""
        if gate.get("claims_checked"):
            # Claims were raised and examined. The verdict chip says so, and a
            # second sentence saying the same thing would be the two-carriers
            # defect this file exists to avoid.
            return CONCLUSION_UNVERIFIED, ""
        return CONCLUSION_UNVERIFIED, NOTHING_CHECKABLE if about_the_work else ""
    if checkable:
        # The gate was reachable and produced nothing, which can only be the
        # exception path.
        return CONCLUSION_UNVERIFIED, CHECK_DID_NOT_RUN if about_the_work else ""
    return CONCLUSION_UNVERIFIED, NOTHING_RECORDED if about_the_work else ""


def turn_mode(raw: Any) -> str:
    """A requested turn mode, lowercased, or "" for none.

    Unknown values come back UNCHANGED rather than falling to a default, which
    is the opposite of `modes.normalise` and is the right way round here.
    There, a strange value is a stored row a later build wrote and must not
    make a workspace unopenable. Here it is something a caller just asked for
    this second, and answering it with the default would tell them their switch
    worked. The route turns a non-empty non-member into a 400.
    """
    return str(raw or "").strip().lower()


def unknown_turn_mode(raw: Any) -> str:
    """Why a turn mode was refused, naming the two that exist and the two that don't."""
    asked = turn_mode(raw)
    known = ", ".join(TURN_MODES)
    if asked == "execute":
        return (
            "'execute' is not a chat turn mode. Answering a message never starts a "
            "run — a plan is filed for you to confirm, and running it is a separate "
            "step. The word also already means something else here: a WORKSPACE in "
            f"execute mode is one the agent does not take part in. Turn modes are: {known}."
        )
    if asked == "persistent_execute":
        return (
            "'persistent_execute' is no longer a separate chat turn mode: persistent "
            "recovery is always enabled for agent runs. Answering a message still "
            f"does not start runs. Turn modes are: {known}."
        )
    return f"Unknown turn mode {raw!r}. It is one of: {known} — or omit it."


_WORDS = re.compile(r"\w+")


def _ngrams(text: str, n: int) -> set[str]:
    words = [w.lower() for w in _WORDS.findall(text or "")]
    if len(words) < n:
        return set()
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


def repeated_span(
    candidate: str,
    prior: list[str],
    *,
    n: int = NOVELTY_NGRAM_WORDS,
) -> Optional[str]:
    """The first n-gram this reply shares with something already said, if any.

    Deterministic and project-local: it knows nothing about English, only about
    what THIS conversation already contains. That is the whole point — a stock
    phrase is stock because it recurs, and recurrence is observable.
    """
    if not candidate:
        return None
    seen: set[str] = set()
    for text in prior or []:
        seen |= _ngrams(text, n)
    if not seen:
        return None
    words = [w.lower() for w in _WORDS.findall(candidate)]
    for i in range(max(0, len(words) - n + 1)):
        gram = " ".join(words[i:i + n])
        if gram in seen:
            return gram
    return None


def prompt_overhead_tokens() -> int:
    """What this engine's prompt costs before any context is added to it.

    Measured, not declared: `context.default_budget_tokens()` subtracts the
    largest of these from the window before assembling anything, which is what
    stops an assembled context and the prompt carrying it from adding up to more
    than the model can take.
    """
    from app.engines.llm.budget import estimate_tokens

    return estimate_tokens("\n".join(SYSTEM))


def say_once(full: str, short: str, prior_replies: Optional[list[str]] = None) -> str:
    """The long form the first time, the short form after that. One implementation.

    A fixed position has to be stated in full once and must not be a wall
    repeated verbatim — the ethics refusal was emitted word-for-word in five
    consecutive turns of one conversation. But the de-dup that already existed
    for the export refusal compared the CANNED text against the transcript, so
    `said_before` was true for every refusal after the first regardless of what
    had been asked, and every one of them collapsed to eight words:

        "Give me a table: column, transformation, parameter."   -> 8 words
        "Write a summary for my colleague at another company."  -> 8 words
        "What order did you do the preprocessing in?"           -> 8 words
        "For my methods section: state every transformation..." -> 8 words

    The researcher writing a methods section got eight words and no pointer to
    what IS available. So repetition is measured the way this module measures
    every other kind of repetition — an n-gram this text shares with something
    already said here — and what comes back the second time is SHORTER, not
    emptier: `short` still has to say what the position is and where to go next.
    """
    if not full:
        return short or ""
    if repeated_span(full, list(prior_replies or []), n=NOVELTY_NGRAM_WORDS) is None:
        return full
    return short or full


def _budget(scope: str) -> Any:
    """Token budget for one composition, derived rather than picked.

    `ContextBudget` already asks the configured model how much context it has;
    hardcoding 8,000 here meant the number was wrong for every model whose
    window was not 8,000. `input_ceiling` is the same number `understand()`
    uses — one derivation, so a prompt that fits one call fits the other.
    """
    from app.engines.context_engine import ContextBudget
    from app.engines.llm import Budget

    # Two attempts: the first draft, plus one rewrite if it repeats itself.
    return Budget(
        max_total_tokens=ContextBudget.detect().input_ceiling, max_calls=4, scope=scope
    )


def reply(
    message: str,
    *,
    context_blocks: Optional[list[str]] = None,
    restatement: Optional[str] = None,
    style_block: Optional[str] = None,
    self_style_block: Optional[str] = None,
    brief: Optional[list[str]] = None,
    prior_replies: Optional[list[str]] = None,
) -> Optional[str]:
    """Write one reply covering everything this turn asks for, or None offline.

    `brief` is what the HARNESS did this turn, as facts: a plan was filed with N
    steps, three sources responded, a refusal applies. The composer writes the
    sentence; the route no longer carries one.

    None is not an empty reply: the caller falls back to its own honest status
    text rather than emitting a hand-written greeting, which would reintroduce
    the sameness this module removes.
    """
    text = (message or "").strip()
    if not text:
        return None

    try:
        from app.engines.llm import LabrynnLLM, PromptPlan, turn_scope
    except Exception:  # pragma: no cover - import guard
        return None

    volatile = list(context_blocks or [])
    # Measured register, not a described one. "Match their energy" gives the
    # model nothing to match; these are numbers taken from what this person
    # actually types, so it adapts to them instead of to a register guessed here.
    if style_block:
        volatile.append(style_block)
    # Its own habits, measured the same way. This replaces "do not end every
    # message with a question" — a rule that could only ever be as good as the
    # habits somebody anticipated.
    if self_style_block:
        volatile.append(self_style_block)
    if brief:
        volatile.append("WHAT YOU DID THIS TURN (state it in your own words):\n"
                        + "\n".join(f"  - {b}" for b in brief))
    if restatement:
        volatile.append(f"WHAT THEY SEEM TO BE ASKING: {restatement}")
    volatile.append(f"THEIR MESSAGE (match this register and length):\n{text}")

    with turn_scope("converse") as scope:
        llm = LabrynnLLM(scope=scope, temperature=TEMPERATURE)
        budget = _budget(scope)
        plan = PromptPlan(stable=SYSTEM, volatile=volatile)
        res = llm.complete(plan, budget=budget)
        if not res.ok or not (res.text or "").strip():
            # Observed live against gemini: HTTP 200, empty completion, empty
            # reason. Free-text generation returns nothing occasionally, and the
            # route's only alternative is silence — which is the "hi produced no
            # answer" failure all over again. One retry, then the caller says so.
            logger.info("Composed reply empty (%s); retrying once.", res.reason or "no reason given")
            # The retry CHANGES THE PROMPT. Gemini-class models ignore
            # temperature ("uses fixed sampling defaults"), so re-sending the
            # identical plan reproduces the identical empty completion — which
            # is exactly what happened live, twice in a row.
            res = llm.complete(
                PromptPlan(stable=SYSTEM, volatile=volatile + [
                    "Your last attempt returned nothing at all. Answer in plain prose."
                ]),
                budget=budget,
            )
        if not res.ok or not (res.text or "").strip():
            logger.warning("Composed reply unavailable (%s).", res.reason or "empty completion")
            return None
        draft = res.text.strip()

        repeat = repeated_span(draft, list(prior_replies or []))
        if repeat:
            logger.info("Reply repeated an earlier span (%r); asking again.", repeat)
            retry = llm.complete(
                PromptPlan(
                    stable=SYSTEM,
                    volatile=volatile + [
                        "YOU HAVE ALREADY WRITTEN THIS EXACT PHRASE IN THIS "
                        f"CONVERSATION: \"{repeat}\". Repeating it makes every reply "
                        "read the same. Say this one differently.",
                    ],
                ),
                budget=budget,
            )
            if retry.ok and retry.text and retry.text.strip():
                draft = retry.text.strip()
    return draft or None
