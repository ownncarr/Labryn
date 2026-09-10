"""Measure how someone writes, so the reply can match it.

Why measured rather than described
----------------------------------
Telling a model to "match their energy" is a hope. It has no access to what the
person's energy actually is beyond the single message in front of it, and it
falls back on the register it was trained to use with strangers — which is why
every reply arrived sounding like a support desk no matter what was typed.

This module reports observations instead: how long their messages actually run,
whether they capitalise, whether they punctuate, how often they ask questions.
The model is then matching a measurement of this person rather than a guess
about people in general.

No vocabulary lists, and no thresholds either
---------------------------------------------
Deliberately, nothing here recognises a word. A list of greetings ("hi", "hey",
"yo") is exactly the hardcoding that makes a system feel canned: it can only
know the registers someone thought to enumerate, and silently misreads every
one they did not. Every signal below is structural — length, capitalisation,
punctuation, symbol use — so it works on slang, on a language nobody
anticipated, and on a register that did not exist when this was written.

The first version then threw that away one level up: nine hand-picked cut-offs,
each gating an English sentence ("they do not capitalise; neither should you").
Those cut-offs had DEAD BANDS — a person who starts 45% of messages in lowercase
matched neither the >=0.6 branch nor the <=0.2 branch, so the model was told
nothing at all about their capitalisation. A measurement converted into one of
three canned sentences carries less information than the measurement. So the
block now reports percentages and stops: the model is good at reading a number,
and a number has no dead band.

Nothing here decides WHAT to say. It reports how the person writes; the reply is
the model's to compose.
"""
from __future__ import annotations

import logging
import re
import statistics
import unicodedata
from dataclasses import dataclass
from typing import Any, Optional

logger = logging.getLogger("labrynn.style")

#: Below this, measurements are noise and are reported as unknown rather than
#: asserted. One message is not a style, and an invented one makes the reply
#: match a person who is not there.
MIN_MESSAGES = 2

_WORD = re.compile(r"\S+")
_TERMINAL = re.compile(r"[.!?]\s*$")

#: Unicode general categories for symbols proper: maths (Sm), currency (Sc),
#: modifier (Sk) and other (So — which is where emoji live). Letters are
#: excluded in every script, so a Hindi, Russian or Japanese user no longer
#: measures as "100% emoji", which is what a naive [^\x00-\x7F] test reported.
_SYMBOL_CATEGORIES = frozenset({"Sm", "Sc", "Sk", "So"})


def _has_symbol(text: str) -> bool:
    return any(unicodedata.category(ch) in _SYMBOL_CATEGORIES for ch in text)


@dataclass(frozen=True)
class StyleProfile:
    """How this person writes, as measured from their own messages."""

    sample_size: int = 0
    median_words: float = 0.0
    max_words: int = 0
    lowercase_start: float = 0.0     # fraction beginning with a lowercase letter
    terminal_punctuation: float = 0.0
    question_rate: float = 0.0
    exclamation_rate: float = 0.0
    symbol_rate: float = 0.0         # fraction containing emoji / symbols
    caps_rate: float = 0.0           # fraction containing an ALL-CAPS word

    @property
    def measured(self) -> bool:
        return self.sample_size >= MIN_MESSAGES

    def as_prompt_block(self, subject: str = "THIS PERSON") -> Optional[str]:
        """The measurements, as numbers. No thresholds, no imperatives per line.

        Returns None when there is too little to go on — an invented style is
        worse than none.
        """
        if not self.measured:
            return None
        rates = (
            ("first letter lowercase", self.lowercase_start),
            ("ends with . ! or ?", self.terminal_punctuation),
            ("contains a question", self.question_rate),
            ("contains an exclamation", self.exclamation_rate),
            ("contains emoji or symbols", self.symbol_rate),
            ("contains an ALL-CAPS word", self.caps_rate),
        )
        lines = [
            f"HOW {subject} WRITES — measured from their own messages in this "
            f"conversation (n={self.sample_size}). Match it:",
            f"  message length: median {self.median_words:g} words, "
            f"longest {self.max_words}",
        ]
        lines += [f"  {label}: {value:.0%} of messages" for label, value in rates]
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        return {
            "sampleSize": self.sample_size,
            "measured": self.measured,
            "medianWords": self.median_words,
            "maxWords": self.max_words,
            "lowercaseStart": round(self.lowercase_start, 2),
            "terminalPunctuation": round(self.terminal_punctuation, 2),
            "questionRate": round(self.question_rate, 2),
            "exclamationRate": round(self.exclamation_rate, 2),
            "symbolRate": round(self.symbol_rate, 2),
            "capsRate": round(self.caps_rate, 2),
        }


def _has_caps_word(text: str) -> bool:
    return any(len(w) > 1 and w.isupper() and w.isalpha() for w in _WORD.findall(text))


def measure(messages: list[dict[str, Any]], *, include: str = "user") -> StyleProfile:
    """Measure the register of one participant's messages.

    `messages` is the transcript as `store.project_messages` returns it. Only
    the named role is measured. Measuring the user is how a reply matches them;
    measuring `include="agent"` is how the harness sees its OWN habits — the
    only honest way to notice that every reply it writes ends in a question,
    which was previously a hand-written rule in a prompt.
    """
    texts = [
        str(m.get("content") or "").strip()
        for m in (messages or [])
        if str(m.get("role") or "") == include
    ]
    texts = [t for t in texts if t]
    if not texts:
        return StyleProfile()

    counts = [len(_WORD.findall(t)) for t in texts]
    n = len(texts)
    return StyleProfile(
        sample_size=n,
        median_words=round(statistics.median(counts), 1),
        max_words=max(counts),
        lowercase_start=sum(1 for t in texts if t[:1].islower()) / n,
        terminal_punctuation=sum(1 for t in texts if _TERMINAL.search(t)) / n,
        question_rate=sum(1 for t in texts if "?" in t) / n,
        exclamation_rate=sum(1 for t in texts if "!" in t) / n,
        symbol_rate=sum(1 for t in texts if _has_symbol(t)) / n,
        caps_rate=sum(1 for t in texts if _has_caps_word(t)) / n,
    )
