"""The three clips, side by side, so retention can be measured before anything
is designed. HEAD and MID are lifted verbatim from the two shipped versions."""
import re

CHARS = 400
MARKER = " [...] "


def head_clip(ask: str) -> str:
    return ask[:CHARS].rstrip()


def mid_elide(ask: str) -> str:            # the version shipped at 350edb5
    room = CHARS - len(MARKER)
    head = room // 2
    tail = room - head
    return ask[:head].rstrip() + MARKER + ask[-tail:].lstrip()


_SENTENCE = re.compile(r"[^.!?\n]*[.!?\n]+|[^.!?\n]+")
_NAMED = re.compile(r"\w*[\d_]\w*")


def sentence_select(ask: str) -> str:
    """Keep the sentences that NAME something; drop the ones that name nothing."""
    sents = [m.group(0) for m in _SENTENCE.finditer(ask)]
    order = sorted(range(len(sents)), key=lambda i: (-len(_NAMED.findall(sents[i])), i))
    kept, used = set(), 0
    for i in order:
        cost = len(sents[i].strip()) + (len(MARKER) if kept else 0)
        if used + cost > CHARS:
            continue
        kept.add(i); used += cost
    if not kept:
        return (sents[order[0]].strip()[:CHARS - len(MARKER)].rstrip() + MARKER) if sents else ""
    out, prev = [], -1
    for i in sorted(kept):
        if i != prev + 1:
            out.append(MARKER.strip())
        out.append(sents[i].strip())
        prev = i
    if prev != len(sents) - 1:
        out.append(MARKER.strip())
    return " ".join(out)[:CHARS]


SELECTORS = {"HEAD": head_clip, "MID": mid_elide, "SENT": sentence_select}
