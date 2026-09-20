"""Does the answer call the figure what the evidence says it is?

THE DEFECT, from a real run. The harness ran one adjusted fit and recorded
BOTH readings side by side in the observation the model read:

    crude     coefficient = 2.8613333334   (no covariates)
    adjusted  coefficient = 3.9121491229   (controls = ["withdrew"])

and the answer said *"The measured **mean difference** in yield between
treated and control plots is **3.91215** kg."* The number is the adjusted
coefficient and the noun is the crude one's. Every other grounding defect in
this codebase is the engine being right and the fact dying before the reader;
this one inverts it -- the harness disclosed completely and the PROSE
collapsed the distinction. A reader who pastes that sentence into a methods
section has published the wrong estimand with the right digits.

WHY THIS IS NOT A PHRASE LIST WEARING A MODULE'S NAME. Three of the four
things the check consults are read off the evidence item at call time and are
never written down here:

  * `statistic` and `crude.focal.estimate` -- the two numbers, which is what
    anchors the check to ONE figure instead of to a wording;
  * `statistic_name` / `effect_measure` -- the evidence's OWN name for the
    statistic ("coefficient", "odds_ratio"), so the vocabulary that clears an
    answer comes from the engine that computed it;
  * `controls` -- the column names, so the domain nouns are the dataset's and
    not this file's.

The fourth is irreducibly lexical and is admitted as such: to know that a
sentence has called a number a CRUDE difference, something must recognise the
English for a crude difference. No field in the evidence carries what the
answer called the figure. `_CRUDE` below is that list, and it is a list of
statistical terms of art -- "mean difference", "difference in means" -- not of
domain or benchmark nouns. Nothing in this module reaches a model.

THE STANDARD IT WAS BUILT TO. A false positive here tells a researcher their
correct wording is wrong, so the check is anchored on the ADJUSTED FIGURE
APPEARING IN THE SENTENCE and stays silent on every one of:

    "the adjusted mean difference is X"          -> an adjustment qualifier
    "adjusting for withdrew, the difference is X"-> a qualifier and a control
    "the raw difference is +0.04 points"         -> not the adjusted figure
    "crude 2.86, adjusted 3.91"                  -> both figures, one sentence

Measured over 234 recorded (evidence, answer) pairs: **1 fire, 0 false
positives.** A substring matcher for "mean difference" over the same corpus
fires 3 times and 2 are wrong -- one of them on the harness's own adjudication
text. See `ledgers/BUILD_STATNAME.md`.

IT BLOCKS NOTHING. `check()` returns findings. It is not a veto, it does not
touch the answer, and it must not become either in the round that first
computes the rate: 1 in 234 is one occurrence, and precision 1.00 at a sample
size of one is not a measurement.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Optional

# ONE definition of "a sentence", borrowed rather than copied: the module that
# computes the crude/adjusted pair already owns the split, and its docstring
# says why a second copy is where it drifts.
from app.engines.multivariate import _sentences

__all__ = ["Mislabel", "check", "findings"]

#: English for an UNADJUSTED two-group contrast. Terms of art, not domain
#: nouns -- a tariff engine may say "boxes" and this list stays silent.
#:
#: Kept short on purpose. Every word added here is a word that can fire on
#: correct prose, and the corpus says the miss is cheaper than the fire: the
#: 16 answers that name their statistic are cleared by the EVIDENCE side of
#: the check, not by this list being complete.
_CRUDE = re.compile(
    r"\b(?:mean|average|raw|crude|unadjusted|simple|observed|absolute)[\s -]+"
    r"(?:difference|differences|gap|increase|decrease|change|effect)\b"
    r"|\bdifference\s+in\s+means\b",
    re.I,
)

#: Any of these in the same sentence and the check says nothing. Deliberately
#: over-broad: a suppressor that fires too often costs a MISS, and a miss is
#: the cheap error here.
#:
#: `controll(ing|ed|s)` and not `control`. MEASURED: the offending sentence
#: itself contains the words "control plots" -- a control ARM is not an
#: adjustment, and a bare `\bcontrol\b` suppressed the one true positive in
#: the corpus.
_ADJUSTED = re.compile(
    r"\badjust|\bcontroll(?:ing|ed|s)\b|\bcovariat|\bpartial\b|\bnet\s+of\b"
    r"|\bholding\b|\bconditional|\bmultivariat|\bregress|\bmodel\b",
    re.I,
)

#: Fewer than this many significant digits and a "rounding" of the figure is
#: just a digit. At 1, "the answer quotes 3.9121" is true of any answer
#: containing a `4`.
_MIN_SIGNIFICANT = 2


@dataclass(frozen=True)
class Mislabel:
    """One sentence that gave an adjusted figure a crude figure's name."""

    ref: str
    statistic: float
    statistic_name: str
    controls: tuple[str, ...]
    crude: float
    label: str
    sentence: str

    def detail(self) -> str:
        controls = ", ".join(self.controls)
        return (
            f'the answer calls {self.statistic:.6g} a "{self.label}", and it is not one: '
            f"it is the {self.statistic_name or 'adjusted estimate'} with "
            f"{controls} held fixed. The mean difference this run measured is "
            f"{self.crude:.6g}. Say \"{self.statistic_name or 'adjusted estimate'} "
            f"adjusting for {controls}\", or quote {self.crude:.6g}."
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "ref": self.ref,
            "statistic": self.statistic,
            "statisticName": self.statistic_name,
            "controls": list(self.controls),
            "crude": self.crude,
            "label": self.label,
            "sentence": self.sentence,
            "detail": self.detail(),
        }


def _text(value: Any) -> str:
    """Normalised so a narrow no-break space or an en dash cannot hide a hit.

    NFKC is not cosmetic here: answers in this corpus separate a figure from
    its unit with U+202F ("3.91215 kg"), and a soft hyphen inside
    "odds­ratio" is invisible to a literal match.
    """
    t = unicodedata.normalize("NFKC", str(value or ""))
    return re.sub(r"[­‐-―]", "-", t)


def _number(value: Any) -> Optional[float]:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _renderings(value: float) -> list[str]:
    """Every plausible rounding of one figure, at or above the digit floor.

    The sign is dropped. An answer that writes a negative coefficient as
    "-3.06" and one that writes "a decrease of 3.06" are the same claim, and
    requiring the minus sign would miss the second.
    """
    out: list[str] = []
    for places in range(0, 9):
        rendered = f"{abs(value):.{places}f}"
        if len(rendered.replace(".", "").lstrip("0")) < _MIN_SIGNIFICANT:
            continue
        out.append(rendered)
        if "." in rendered and rendered.endswith("0"):
            trimmed = rendered.rstrip("0").rstrip(".")
            if len(trimmed.replace(".", "").lstrip("0")) >= _MIN_SIGNIFICANT:
                out.append(trimmed)
        if len(out) > 16:
            break
    return out


def _holds(sentence: str, value: Optional[float]) -> bool:
    if value is None:
        return False
    return any(
        re.search(r"(?<![\d.])" + re.escape(r) + r"(?![\d])", sentence)
        for r in _renderings(value)
    )


def _name_forms(meta: Mapping[str, Any]) -> list[str]:
    """What the EVIDENCE calls this statistic, in the spellings prose uses.

    `odds_ratio` is never written with an underscore in an answer, and it is
    written both "odds ratio" and "odds-ratio" in this corpus.
    """
    raw = str(meta.get("statistic_name") or meta.get("effect_measure") or "").strip().lower()
    if not raw:
        return []
    spaced = raw.replace("_", " ")
    return [f for f in {spaced, spaced.replace(" ", "-"), spaced.replace(" ", "")} if f]


def check(answer: str, metas: Iterable[Mapping[str, Any]]) -> list[Mislabel]:
    """Sentences in `answer` that misname an adjusted figure `metas` recorded.

    `metas` is the `meta` mapping of each recorded observation -- plain dicts,
    so this module does not import the ledger and a test does not need one.
    An item it cannot read is an item it says nothing about.
    """
    text = _text(answer)
    if not text.strip():
        return []
    sentences = _sentences(text)
    out: list[Mislabel] = []
    seen: set[tuple[str, str]] = set()

    for meta in metas or ():
        if not isinstance(meta, Mapping):
            continue
        controls = tuple(str(c) for c in (meta.get("controls") or ()) if str(c).strip())
        if not controls:
            # No covariates, no adjustment, nothing to be misnamed as crude.
            continue
        statistic = _number(meta.get("statistic"))
        crude = meta.get("crude")
        crude_value = (
            _number(((crude or {}).get("focal") or {}).get("estimate"))
            if isinstance(crude, Mapping)
            else None
        )
        if statistic is None or crude_value is None:
            # The check exists because the harness computed BOTH. Without the
            # twin there is no second reading to have been confused with.
            continue
        names = _name_forms(meta)
        ref = str(meta.get("ref") or meta.get("ref_id") or "")

        for sentence in sentences:
            if not _holds(sentence, statistic):
                continue
            if _holds(sentence, crude_value):
                # Both figures in one sentence. Also the case where the
                # adjustment moved the estimate less than the quoted
                # precision -- then the two words mean the same number and
                # the distinction the check protects does not exist.
                continue
            lowered = sentence.lower()
            if any(n in lowered for n in names):
                continue
            if any(re.search(re.escape(c), sentence, re.I) for c in controls):
                continue
            if _ADJUSTED.search(sentence):
                continue
            hit = _CRUDE.search(sentence)
            if not hit:
                # An unlabelled figure is not a mislabelled one. Firing here
                # costs 2 extra findings on the one true case and buys
                # nothing; measured, and declined.
                continue
            key = (ref, sentence)
            if key in seen:
                continue
            seen.add(key)
            out.append(Mislabel(
                ref=ref,
                statistic=statistic,
                statistic_name=(names[0] if names else ""),
                controls=controls,
                crude=crude_value,
                label=hit.group(0),
                sentence=sentence,
            ))
    return out


def findings(answer: str, metas: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """`check`, as the plain dicts a filed artifact carries."""
    return [m.to_dict() for m in check(answer, metas)]
