"""Asking the user a question with options, instead of guessing.

Why this replaces the framing modal
-----------------------------------
The Socratic framing modal asked four open-ended questions in free-text boxes
before a run, whether or not anything was actually ambiguous. It had two
problems and they are both fatal:

* It fired unconditionally, so it taxed every investigation to resolve
  ambiguity that usually was not there.
* Its questions were GENERATED, and when generation failed the browser
  fabricated four of them complete with invented thresholds
  (">15% divergence (p < 0.001)", "ROC-AUC > 0.85") rendered identically to
  real ones. A prompt for the user's intent that invents the user's intent is
  worse than no prompt.

This is the opposite shape: the agent asks only when it is genuinely blocked,
asks about ONE decision, and offers concrete options the user picks from.

The rule that keeps it honest
-----------------------------
**An option must be a choice the harness can actually act on differently.** A
question whose answers all lead to the same behaviour is decoration, and the
`because` field is what stops it: the agent must state what it could not
determine, and a question with no stated blocker is refused. "Confused" has to
be a fact about the run, not a conversational tic.

The second guard is against the fabrication the modal shipped: an option that
names a COLUMN must name a column that exists in the profiled data. The agent
cannot offer "split by region" for a dataset with no region column, which is
exactly the kind of plausible-sounding invention that made the old modal
untrustworthy.

What this deliberately does NOT do
----------------------------------
It does not let the agent ask instead of measuring. A question is cheap for the
agent and expensive for the user, so `MAX_PER_TURN` is 1: an agent that would
rather interview than profile the file is not being careful, it is stalling.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

#: One question per turn. The agent has tools; asking is the last resort, not a
#: substitute for using them.
MAX_PER_TURN = 1
#: Claude Code's shape: enough choices to be a real decision, few enough to
#: read at a glance. Below 2 it is not a question; above 4 it is a form.
MIN_OPTIONS = 2
MAX_OPTIONS = 4
#: The chip label. Short because it is rendered as a tag beside the question.
MAX_HEADER_CHARS = 16
#: Used when the model gave no header at all. The chip is decoration beside a
#: question that is rendered in full, so an absent tag is not worth the
#: question it used to cost -- see `Question.validate`.
FALLBACK_HEADER = "Which one?"

#: Every question ALWAYS carries a free-text escape hatch, supplied by the
#: runtime rather than authored by the agent. Two reasons it is not optional:
#: a fixed list of options is a claim that the agent enumerated the
#: possibilities, and it will sometimes be wrong; and the user knows things
#: about their own data that no profile contains. A question the user cannot
#: answer in their own words is an interrogation.
#:
#: The agent must therefore NOT write its own "Other" — it would spend one of
#: the two-to-four slots restating something the UI already provides.
OTHER_LABELS = frozenset({
    "other", "others", "other…", "other...", "something else", "something else entirely",
    "none of these", "none of the above", "custom", "let me type", "write my own",
    "i'll specify", "i will specify", "not listed",
})


class ClarifyError(ValueError):
    """The question would be unusable or dishonest, and why."""


@dataclass
class Option:
    """One choice. `label` is what the user clicks."""

    label: str
    #: What picking this actually means for the run. Not decoration: two
    #: options whose descriptions are interchangeable are one option.
    description: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"label": self.label, "description": self.description}


@dataclass
class Question:
    """One decision the harness cannot make for the user."""

    question: str
    #: Short tag, e.g. "Target" or "Split by".
    header: str
    options: list[Option]
    #: What the harness could not determine on its own. A question without one
    #: is refused — see the module docstring.
    because: str
    #: True when the answers are not mutually exclusive, so the user ticks
    #: several. Single-choice is the default because most decisions are one.
    multi_select: bool = False
    id: str = field(default_factory=lambda: f"q-{uuid.uuid4().hex[:8]}")
    #: What `validate` had to FIX to keep this question, one sentence each.
    #: Empty on a clean question. It is the record that keeps "the model keeps
    #: omitting the blocker" observable now that omitting it no longer costs
    #: the whole question -- see `validate`.
    repairs: list[str] = field(default_factory=list)

    def validate(self, *, known_columns: Optional[Iterable[str]] = None) -> None:
        """REPAIR what can be repaired; refuse only what cannot be asked.

        WHY THIS IS NOT A LIST OF REFUSALS ANY MORE. Every rule below was once
        a `raise`, and each was defensible on its own: a question with no
        stated blocker is a conversational tic, an authored "Other" spends a
        slot the UI already provides, an option naming a column that does not
        exist is the fabrication the deleted framing modal shipped. The
        COMPOSITION is what was catastrophic. The caller
        (`understanding._structured_clarification`) has one handler for
        `ClarifyError` and it drops the question, its header, its `because` and
        every one of its other options -- so the fallback for "this question is
        badly formed" was "ask nothing", which a user cannot tell apart from
        "nothing needed clarifying".

        MEASURED, and the number is what settled this rather than a preference.
        In the whole live store -- 275 projects, 557 messages, 278 agent
        replies -- the `clarify_pending` journal holds **0 rows**: not one
        structured, clickable question has ever been recorded. Over the same
        traffic **20** agent replies end on a question mark and **24** pair a
        question with an enumerated list, i.e. two dozen questions the user was
        asked in prose and could not click, and which `resume` therefore cannot
        bind an answer to. Both field audits caught this at a different line --
        at the "Other" rule, and at the blank `because` on the milestone's own
        request -- which is one defect twice, not two defects.

        So the strictness is KEPT and its blast radius is cut to the field that
        failed. Of the checks here, eight drop or clip one field and two still
        refuse, because after them there is no question left to ask:

        * nothing was asked at all -- there is no repair for an empty question;
        * fewer than MIN_OPTIONS survive -- one option is a statement, and a
          question the user cannot choose within is not what this produces.

        `because` IS STILL A RULE AND IT NO LONGER COSTS THE QUESTION, which is
        the one judgement call here, so the argument is written down. The field
        exists to stop a question "whose answers all lead to the same
        behaviour". But the OPTIONS are the direct test of that -- two to four,
        distinct, each describing what picking it does, every column-naming one
        checked against the real schema -- and `because` is a proxy for a
        property this method already measures three other ways. A proxy whose
        false positive costs 100% of the feature, and whose true positive costs
        a slightly thinner question, is the wrong way round. The omission is
        recorded on `repairs` instead, so it stays observable.
        """
        self.repairs = []
        question = str(self.question or "").strip()
        if not question:
            raise ClarifyError("a question needs to actually ask something")
        if not question.endswith("?"):
            question = question.rstrip(".!: ") + "?"
            self.repairs.append(
                "the question was not phrased as one; a question mark was added"
            )
        self.question = question

        header = str(self.header or "").strip()
        if len(header) > MAX_HEADER_CHARS:
            self.repairs.append(
                f"header {header!r} was {len(header)} characters and was clipped to "
                f"{MAX_HEADER_CHARS} - it is a tag, not a sentence"
            )
            header = header[:MAX_HEADER_CHARS].rstrip()
        if not header:
            # The chip needs a word. A fixed one rather than a slice of the
            # question: a chip reading "Which of the fo" is worse than a
            # generic one, and the question itself is rendered beside it.
            header = FALLBACK_HEADER
            self.repairs.append(
                f"no header was given for the chip; {FALLBACK_HEADER!r} was used"
            )
        self.header = header

        because = str(self.because or "").strip()
        if not because:
            self.repairs.append(
                "asked without saying what could not be determined. The user cannot "
                "tell from this whether answering changes anything; the options are "
                "all they have to go on."
            )
        self.because = because

        kept: list[Option] = []
        seen: set[str] = set()
        for option in self.options:
            label = str(option.label or "").strip()
            if not label:
                self.repairs.append(
                    "dropped an option with no label - it is what the user clicks"
                )
                continue
            if label.lower() in seen:
                self.repairs.append(
                    f"dropped a second option carrying the same label as {label!r}. "
                    "Identical choices are not a choice."
                )
                continue
            if label.lower().rstrip(".…") in {o.rstrip(".…") for o in OTHER_LABELS}:
                self.repairs.append(
                    f"dropped {label!r} - a free-text option is always offered "
                    "automatically, so writing one spends a slot restating what the "
                    "user already has."
                )
                continue
            # The fabrication guard. An option that names a COLUMN must name one
            # that exists: offering "split by region" for a dataset with no
            # region column is the plausible-sounding invention that made the
            # old framing modal untrustworthy.
            #
            # IT DROPS THE OPTION RATHER THAN THE QUESTION, and that is STRICTLY
            # safer than the refusal it replaces, not a relaxation of it: the
            # invented choice is gone either way, and the honest ones beside it
            # survive. The refusal deleted the fabrication and the real
            # alternatives together, so a model that offered three good options
            # and one invented column was treated exactly like a model that
            # invented all four.
            if known_columns is not None:
                unknown = _columns_not_in([label], known_columns)
                if unknown:
                    self.repairs.append(
                        f"dropped {label!r} - it names column(s) this data does not "
                        f"have: {unknown}. Columns available: {sorted(known_columns)}."
                    )
                    continue
            seen.add(label.lower())
            kept.append(option)

        if len(kept) > MAX_OPTIONS:
            self.repairs.append(
                f"{len(kept)} options were offered; kept the first {MAX_OPTIONS}. "
                "More than that is a form, not a question."
            )
            kept = kept[:MAX_OPTIONS]
        if len(kept) < MIN_OPTIONS:
            raise ClarifyError(
                f"a question needs {MIN_OPTIONS}-{MAX_OPTIONS} options and "
                f"{len(kept)} survived. One option is a statement; five is a form."
                + (" Repaired before refusing: " + "; ".join(self.repairs)
                   if self.repairs else "")
            )
        self.options = kept

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "question": self.question,
            "header": self.header,
            "because": self.because,
            "multiSelect": self.multi_select,
            "options": [o.as_dict() for o in self.options],
            #: The UI must always render a free-text choice alongside these.
            #: Sent explicitly rather than left as a convention, so a client
            #: cannot omit it by not knowing about it.
            "allowsOther": True,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Question":
        options = [
            Option(label=str(o.get("label") or ""), description=str(o.get("description") or ""))
            for o in (raw.get("options") or [])
            if isinstance(o, dict)
        ]
        q = cls(
            question=str(raw.get("question") or ""),
            header=str(raw.get("header") or ""),
            options=options,
            because=str(raw.get("because") or ""),
            multi_select=bool(raw.get("multiSelect") or raw.get("multi_select")),
        )
        if raw.get("id"):
            q.id = str(raw["id"])
        return q


#: A label that looks like it is naming a column: a bare identifier, or one in
#: backticks or quotes. Deliberately narrow — a false positive here would
#: refuse an honest question, so only clear column references are checked.
_COLUMN_REF = re.compile(r"[`'\"]([A-Za-z_][A-Za-z0-9_]{2,})[`'\"]")


def _columns_not_in(labels: list[str], known: Iterable[str]) -> list[str]:
    have = {str(c).strip().lower() for c in known}
    missing: list[str] = []
    for label in labels:
        for match in _COLUMN_REF.finditer(label):
            name = match.group(1)
            if name.lower() not in have and name.lower() not in missing:
                missing.append(name.lower())
    return missing


def build(raw_questions: Any, *, known_columns: Optional[Iterable[str]] = None) -> list[Question]:
    """Validate what the model emitted, or refuse with a relayable sentence."""
    if not isinstance(raw_questions, list) or not raw_questions:
        raise ClarifyError(
            "ask_user needs a `questions` list. Each entry needs question, header, "
            "because, and 2-4 options."
        )
    if len(raw_questions) > MAX_PER_TURN:
        raise ClarifyError(
            f"one question per turn ({len(raw_questions)} given). Ask the one that "
            "actually blocks you; the rest can wait until this is answered, and most "
            "of them will be answered BY it."
        )
    questions: list[Question] = []
    for raw in raw_questions:
        if not isinstance(raw, dict):
            raise ClarifyError("each question must be an object")
        q = Question.from_dict(raw)
        q.validate(known_columns=known_columns)
        questions.append(q)
    return questions


def describe(questions: list[Question]) -> str:
    """The question as the agent's own observation, so the turn record shows it.

    Written for the transcript, not the UI: a run whose log does not contain
    the question it stopped on is a run nobody can reconstruct.
    """
    lines = ["ASKED THE USER — waiting for an answer, nothing was assumed:"]
    for q in questions:
        kind = ("pick any that apply, or type your own" if q.multi_select
                else "pick one, or type your own")
        lines.append(f"  [{q.header}] {q.question} ({kind})")
        # OMITTED WHEN BLANK rather than printed empty. `validate` now repairs a
        # missing blocker instead of discarding the question, so "could not
        # determine:" with nothing after it is a reachable line, and a dangling
        # label in the transcript reads as a truncated record.
        if q.because:
            lines.append(f"    could not determine: {q.because}")
        for o in q.options:
            suffix = f" — {o.description}" if o.description else ""
            lines.append(f"    - {o.label}{suffix}")
    return "\n".join(lines)


def format_answer(question: Question, chosen: list[str]) -> str:
    """The user's answer, as the text the next turn reads.

    Answers are turned into a plain sentence rather than a structure because
    the agent's next turn reads a transcript: a choice the model has to
    deserialise is a choice it can misread.
    """
    valid = {o.label.lower(): o.label for o in question.options}
    # An answer that is not one of the options is the "Other" path: kept
    # VERBATIM rather than coerced to the nearest option, because the whole
    # point of offering it is that the enumeration was incomplete.
    picked = [valid.get(c.strip().lower(), c.strip()) for c in chosen if str(c).strip()]
    if not picked:
        return f"The user skipped: {question.question}"
    if question.multi_select:
        return f"{question.question} The user chose: {', '.join(picked)}."
    return f"{question.question} The user chose: {picked[0]}."


# ---------------------------------------------------------------------------
# CONTINUATION — rejoining an answer to the question it answers
# ---------------------------------------------------------------------------
#
# `format_answer` above has existed and been correct since this module was
# written, and had ZERO production callers. It was never the missing piece on
# its own: the piece that was missing is the RECORD that says which question is
# outstanding, because without one there is nothing for an answer to be an
# answer TO.
#
# Measured before this was written, against the live store: 444 messages across
# 110 projects, 112 places where an agent reply is followed by a user turn, and
# ZERO rows anywhere recording that a question was asked — while the same
# traffic produced a real four-option question on 6 of 20 ambiguous asks. The
# question left the process in the HTTP response and nowhere else, and the
# client held it in React state that a refresh discards. So the user's answer
# arrived as bare text with nothing tying it to what was asked, and the harness
# had no honest choice but to read it as a brand-new turn.
#
# THE BINDING IS SERVER-SIDE AND DURABLE, and it is deliberately NOT inferred
# from the words of the answer. There is no list of answer shapes here — no
# "yes", no "the first one", no option letters. The only thing that makes a
# turn an answer is that THIS project has an outstanding question whose own
# options contain what was typed, or a client that names the question's id.
# Everything else is a new turn and behaves exactly as it does today.

#: `store.save_socratic(project_id, STORE_KIND, ...)` /
#: `store.latest_socratic(project_id, STORE_KIND)`. That table is a per-project
#: append-only JSON journal keyed by `kind`, its schema comment already blesses
#: a non-socratic ledger living in it (`engines/memory`), and it needs no
#: migration. Consuming a record is `save_socratic(project_id, STORE_KIND, {})`
#: — append-only, so the journal still shows what was asked and when.
STORE_KIND = "clarify_pending"


def pending(question: Question, *, task: str, asked_in_message: str) -> dict[str, Any]:
    """The record that lets the NEXT turn rejoin an answer to this question.

    Three fields and no more. `task` is the turn that was blocked — the thing
    to resume, which is the whole point and the one thing the transport never
    carried. `asked_in_message` is the id of the agent message that asked, and
    it is what makes staleness impossible to get wrong: an answer is only an
    answer if the question is still the last thing said.
    """
    return {
        "question": question.as_dict(),
        "task": str(task or "").strip(),
        "askedInMessage": str(asked_in_message or ""),
    }


def resume(
    record: Optional[dict[str, Any]],
    text: str,
    *,
    last_message_id: Optional[str],
    answers_question_id: Optional[str] = None,
) -> Optional[str]:
    """The text the next turn should read, or None when nothing is resumed.

    None is the common case and the safe one: the caller then behaves exactly
    as it does today, because resuming the WRONG task is worse than resuming
    nothing. Four independent things must hold, and each is a refusal the
    synthetic regression pins:

    * there is an outstanding question for this project (`{}` is a consumed
      record, and the absence of one is the answer-to-a-question-never-asked
      case);
    * it was asked in the message the transcript still ends with, so a question
      the user scrolled past and ignored cannot capture an unrelated turn later;
    * the answer is bound to it — the whole text is one of the labels THIS
      question offered, or every comma-separated part of it is, or the client
      named the question's id. Labels are generated per question, so this is
      the opposite of a vocabulary: nothing here knows any word in advance;
    * the record names a task to go back to.

    TWO ANSWERS STILL DO NOT BIND WITHOUT THE ID, both stated rather than
    guessed at, because an arbitrary sentence is indistinguishable from a new
    ask and a harness that guessed would sometimes resume a task the user had
    abandoned:

    * a free-text "Other" answer, by construction — it is not one of the
      labels, which is the whole point of offering it;
    * a MULTI-SELECT answer to a question whose labels themselves contain
      commas. Measured on the live route: 1 of 9 real questions, e.g. options
      reading "Two predictive models (e.g., linear regression vs random forest)
      …". `chosen.join(', ')` is then genuinely ambiguous text and where the
      boundaries fall cannot be recovered. A single click on such a label binds
      fine — that is what trying the whole string first buys.
    """
    if not isinstance(record, dict) or not record.get("question"):
        return None
    if not str(record.get("task") or "").strip():
        return None
    asked_in = str(record.get("askedInMessage") or "")
    if not asked_in or asked_in != (last_message_id or ""):
        return None

    question = Question.from_dict(record["question"])
    whole = str(text or "").strip()
    if not whole:
        return None

    # THE WHOLE STRING IS TRIED AS ONE LABEL FIRST, and that ordering is the
    # rule and not a preference. Nothing forbids a comma inside a label — the
    # model writes them — and splitting first would shred "Depth, by doline"
    # into two things that match nothing, refusing an answer the user really
    # did click. The same ordering is what keeps a free-text answer intact:
    # `format_answer` takes `picked[0]` on a single-select question, so a
    # sentence split on its commas would be delivered to the next turn with
    # everything after the first comma missing.
    offered = {o.label.strip().lower() for o in question.options}
    parts = [p.strip() for p in whole.split(",") if p.strip()]

    if whole.lower() in offered:
        chosen = [whole]
    elif parts and all(p.lower() in offered for p in parts):
        # `chosen.join(', ')` — the live transport, for a multi-select answer.
        chosen = parts
    elif answers_question_id and answers_question_id == question.id:
        # What the id buys, and it is exactly two things: a free-text "Other"
        # answer, and a multi-select join the labels' own commas made
        # ambiguous. Kept whole and VERBATIM either way — the point of the
        # escape hatch is that the enumeration was incomplete, so nothing here
        # may tidy the sentence into an option, and `format_answer` renders a
        # multi-select join unchanged.
        chosen = [whole]
    else:
        return None

    # `format_answer` is what turns the choice into a sentence. It was written
    # for this and never called; nothing here re-implements it.
    return f"{record['task']}\n\n{format_answer(question, chosen)}"
