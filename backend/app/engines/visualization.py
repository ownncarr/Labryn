"""The one chart vocabulary, and the precedence that picks one thing from it.

Why this is an engine and not six more lines in the chat route
--------------------------------------------------------------
A chart form was decided in FOUR places that nothing kept in sync: the intent
lexicon and the block builder in `api/projects.py`, the collapse at the end of
`artifacts._grouped_bar_chart`, and the renderer's switch. Measured, at the
commit that added this module::

    artifacts.from_steps(chart_form='network')          -> grouped-bar
    artifacts.from_steps(chart_form='timeline')         -> grouped-bar
    artifacts.from_steps(chart_form='totally-made-up')  -> grouped-bar

**A form nothing can draw was drawn as a bar chart, silently.** That is the
expensive half. Adding a seventh form means editing four places, and forgetting
one of them does not fail — it ships a bar chart with a confident title. So the
value here is not the branches; it is that the vocabulary has ONE owner and an
unsupported form is NAMED rather than guessed at.

The precedence rule, which is the whole of the rest of this module
------------------------------------------------------------------
    current explicit  >  prior explicit  >  inferred default

It reads like a truism and it was false in two of the three places it was
applied. Both failures had the same shape — a slot that could be filled from
the current turn was instead filled from a flat blob of the last five turns, in
which the current turn is indistinguishable from the previous four:

  * **COLUMN.** The old resolver returned the first match in *dataset column
    order*, so with `region, revenue, headcount` a turn 1 of "bar chart of
    revenue by region" followed by a turn 2 of "now headcount" charted
    **revenue** and said so: *"Done — I measured `revenue` by `region`."* Every
    number in it was real. It answered a question nobody asked.
  * **FORM.** The old gate was "does the current turn contain any chart word",
    not "does the current turn name a form". So "now show me a chart of
    headcount" after "show me a line graph" discarded the prior explicit style
    and returned the inferred default.

And one level below that, inside a single turn, an incidental word beat an
explicit instruction because the cascade was flat::

    "a bar chart of revenue by region where sales happened"  -> geo-map
    "a line graph of the distribution of revenue"            -> histogram

`where` and `distribution` describe a shape; `bar chart` and `line graph` are
the user naming the chart. So the lexicon is in TWO TIERS and the rule is the
same one: what the user NAMED outranks what the harness INFERRED.

What this module deliberately does not hold
-------------------------------------------
Not the 326-line block builder in the chat route. Extracting a live route is a
mechanical move that needs a byte-identical proof of its own, and mixing it
with a behaviour change would make both unreviewable.

Not `network` and not `timeline`. Nothing measured says anyone asked for them.
`KNOWN_FORMS` is what makes adding one cheap and loud when someone does.
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

#: Every form the harness has both a producer and a renderer for. A string
#: outside this set is not silently redrawn; see `render_form`.
KNOWN_FORMS = frozenset({
    "grouped-bar", "line", "scatter", "heatmap", "geo-map", "histogram",
    "pie", "donut", "area", "bubble",
})

#: Forms with no geometry of their own. A histogram IS bars over bins, which is
#: why the chat route already rewrote its own blocks to `grouped-bar` by hand —
#: that rewrite was the fourth uncoordinated copy of this fact.
ALIASES = {"histogram": "grouped-bar"}

#: What a producer draws when it was told nothing.
DEFAULT_FORM = "grouped-bar"

#: The same vocabulary, in the register a reply is written in. It lived in the
#: chat route as a dict literal beside one `.get`, which made the English name
#: of a form the one fact about the vocabulary this module did NOT own — and
#: the note that says which form was lost has to say it in English.
FORM_LABELS = {
    "line": "line graph",
    "grouped-bar": "bar chart",
    "scatter": "scatter plot",
    "heatmap": "heatmap",
    "histogram": "histogram",
    "geo-map": "map",
    "pie": "pie chart",
    "donut": "donut chart",
    "area": "area chart",
    "bubble": "bubble chart",
}


def form_label(form: str) -> str:
    """This form, named the way a reply names it."""
    return FORM_LABELS.get(str(form or ""), "visualization")

#: Does this text ask for a picture at all? The ROUTING gate, kept here with
#: the rest of the vocabulary rather than beside the route that consumes it.
#: Deliberately wide — `view`, `growth` and `map` are in it — because the cost
#: of a false positive is a deterministic chart nobody wanted and the cost of a
#: false negative is the model improvising one.
MENTIONS_A_CHART = re.compile(
    r"\b(chart|graph|plot|visuali[sz]e|bar\s+graph|bar\s+chart|line\s+graph|line\s+chart|"
    r"scatter(?:\s+plot)?|bubble\s+chart|bubble\s+plot|heat\s*map|heatmap|"
    r"histogram|pie\s+chart|donut\s+chart|area\s+chart|area\s+graph|"
    r"map|growth|view)\b",
    re.I,
)

#: TIER 1 — the user NAMED the chart. Ordered, and the order is load-bearing
#: only where two names can occur in one phrase: "heat map" contains "map", so
#: heatmap is tested first and geo-map cannot steal it.
_EXPLICIT: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("heatmap", re.compile(r"\bheat\s*map\b|\bheatmap\b", re.I)),
    ("donut", re.compile(r"\bdonut\s+(?:chart|graph|plot)\b", re.I)),
    ("pie", re.compile(r"\bpie\s+(?:chart|graph|plot)\b", re.I)),
    ("area", re.compile(r"\barea\s+(?:chart|graph|plot)\b", re.I)),
    ("bubble", re.compile(r"\bbubble\s+(?:chart|graph|plot)\b", re.I)),
    ("histogram", re.compile(r"\bhistogram\b", re.I)),
    ("scatter", re.compile(r"\bscatter(?:\s*plot)?\b", re.I)),
    ("geo-map", re.compile(r"\bmap\b", re.I)),
    ("line", re.compile(r"\bline\s+(?:chart|graph|plot)\b|\btrend\s+line\b", re.I)),
    ("grouped-bar", re.compile(r"\bbar\s+(?:chart|graph|plot)\b", re.I)),
)

#: TIER 2 — the user described a shape or a place and left the form to us.
#: Every one of these lost to tier 1 the moment the tiers existed, and each one
#: had beaten an explicit instruction before that.
_HINTED: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("geo-map", re.compile(r"\blocations?\b|\bwhere\b", re.I)),
    ("histogram", re.compile(r"\bdistribution\b", re.I)),
    ("line", re.compile(r"\brise\b|\btrend\b|\bover\s+time\b|\bsince\b", re.I)),
)

#: How a resolution was reached. Returned beside every answer, because a slot
#: that silently inherited a previous turn and a slot the user just typed are
#: the same string and must not be the same fact.
CURRENT_EXPLICIT = "current_explicit"
PRIOR_EXPLICIT = "prior_explicit"
INFERRED_DEFAULT = "inferred_default"


def named_form(text: str) -> Optional[str]:
    """The form this text NAMES, or None. Tier 1 only — never a guess."""
    for form, pattern in _EXPLICIT:
        if pattern.search(text or ""):
            return form
    return None


def hinted_form(text: str) -> Optional[str]:
    """The form this text's shape words suggest, or None. Tier 2 only."""
    for form, pattern in _HINTED:
        if pattern.search(text or ""):
            return form
    return None


#: A picture the user NAMED, whatever it is. POSITIONAL, AND IT HOLDS NO LIST
#: OF FORMS: the word sitting immediately against the chart noun is the form
#: the user asked for. `pie chart`, `box plot`, `network graph`. That is the
#: only rule that can have a FLOOR - a list of six cannot, and the list this
#: module shipped with was six short. Measured at the commit before this
#: one, in two fresh domains: `pie`, `area`, `bubble`, `box`, `network`,
#: `timeline`, `donut`, `violin` and `waterfall` all resolved to
#: `('grouped-bar', 'inferred_default')` - byte-identical to what a turn
#: naming no form at all returns - and the reply said nothing on 18 of 18.
_A_NAMED_PICTURE = re.compile(
    r"\b([a-z][a-z-]{1,})[\s-]+(?:chart|graph|plot|map)\b", re.I
)

#: ENGLISH GRAMMAR, NOT A VOCABULARY. These are the words that can sit
#: against a noun without naming anything, so that "the chart" is not
#: reported back as a form called `the`. Nothing in here is a chart form, a
#: domain noun or a column name, and no benchmark can move it. Measured over
#: the whole recorded corpus (222 asks, 72 `<word> <chart-noun>` phrases):
#: 58 named a form this harness draws, 14 named one it cannot, and ZERO
#: matched a word in this set.
_NOT_A_FORM = frozenset({
    "a", "an", "the", "this", "that", "these", "those", "another", "other",
    "my", "your", "our", "their", "its", "his", "her", "some", "any",
    "each", "every", "one", "new", "same", "second", "first", "last",
})


def unsupported_form(text: str) -> Optional[str]:
    """The picture this text NAMES that nothing here can draw, or None.

    `resolve_form` ERASES THIS, AND THAT IS THE DEFECT. It returns the
    default with `inferred_default`, which is the same answer it gives a
    turn that named no form at all, so `render_form` - which exists to name
    exactly this loss and CAN name it - is never handed the loss to name.

    THIS DOES NOT MAKE THE FORM DRAWABLE. `KNOWN_FORMS` is unchanged and
    deliberately so: a form added there that nothing can draw turns a silent
    collapse into a broken render, which is worse. The caller draws what it
    always drew and SAYS what it could not draw - see
    `ledgers/BUILD_DELIVERY.md` §G3.5 for the measurement that chose
    disclosure over implementation.

    None when the turn named a form this harness HAS, because there is then
    nothing lost to report; None when it named no picture at all. A note
    that always fires is noise.
    """
    if named_form(text):
        return None
    for match in _A_NAMED_PICTURE.finditer(text or ""):
        if match.group(1).lower() in _NOT_A_FORM:
            continue
        return " ".join(match.group(0).split()).lower()
    return None


def resolve_form(current: str, prior: str = "") -> tuple[str, str]:
    """`(form, how)` under `current explicit > prior explicit > inferred`.

    The hint tiers sit BELOW both explicit tiers, in both turns, because a
    hint is the harness reading between the lines and an explicit name is not.
    A prior turn's hint still outranks the bare default: "population since
    2016" then "show me that" keeps the line.
    """
    for text, how in ((current, CURRENT_EXPLICIT), (prior, PRIOR_EXPLICIT)):
        form = named_form(text)
        if form:
            return form, how
    # A HINT IS INFERENCE, AND SAYS SO. Both tiers of hint report
    # `inferred_default`, because the invariant has exactly three levels and a
    # caller that treated "the harness read `where` and guessed a map" as a
    # user instruction would be inheriting the confusion this module removed.
    for text in (current, prior):
        form = hinted_form(text)
        if form:
            return form, INFERRED_DEFAULT
    return DEFAULT_FORM, INFERRED_DEFAULT


def wants_a_picture(current: str, prior: str = "", *, about_the_data: bool = False) -> bool:
    """Does THIS turn want a picture drawn at all?

    THE PRECEDENCE THIS MODULE ALREADY OWNS, APPLIED TO THE ONE DECISION IT WAS
    NEVER APPLIED TO. `resolve_form` reads the current turn before the prior one
    for WHICH picture. The gate that decided WHETHER read the two as one blob,
    so a chart word four turns old answered a question nobody had asked about a
    picture. Measured at the commit before this one, in two fresh domains:

        turn 1  "scatter plot of {measure} against {other}"
        turn 2  "in one sentence, how many rows does this dataset have?"
                -> MENTIONS_A_CHART on turn 2          False
                -> MENTIONS_A_CHART on the four-turn blob  True
                -> a scatter plot, and the question never read

      current turn names a picture     -> yes, whatever came before it
      an earlier turn did, AND this
      turn is still about the data     -> yes: this is a chart follow-up
      otherwise                        -> no

    `about_the_data` is the CALLER'S, because only the route knows the dataset's
    column names. That is the whole of the second rule: a turn that names a
    column is adjusting the picture in front of it ("now {other}", "by {b}
    instead", "only where {o} is above 0.6" - none of which carries a chart word
    of its own); a turn that names none of them is a new question.

    THIS IS NOT A NARROWING OF `MENTIONS_A_CHART`. Its width is untouched and
    every sentence that fires it on its own still routes to a chart. What
    changes is only what an OLD turn can do to a NEW one, which is a precedence
    rule and needs no frequency to decide.
    """
    if MENTIONS_A_CHART.search(current or ""):
        return True
    return bool(about_the_data) and bool(MENTIONS_A_CHART.search(prior or ""))


def _terms_for(name: str) -> set[str]:
    """The strings that count as naming this field.

    Whole name, the name with separators spaced out, and any word part of four
    characters or more. The four-character floor is `objective`'s
    `_DISTINCTIVE_CHARS` argument in a second place: a substring route is
    promiscuous, and `id`, `at` or `of` inside a compound name would match
    almost any sentence.
    """
    lowered = name.lower()
    terms = {lowered, lowered.replace("_", " ")}
    terms.update(t for t in re.split(r"[_\W]+", lowered) if len(t) >= 4)
    return {t for t in terms if t}


def mentions_in_order(text: str, names: Iterable[str]) -> list[str]:
    """Every one of `names` this text mentions, IN THE TEXT'S OWN ORDER.

    The order is the fix, and it had gone missing in three separate places. All
    three walked the DATASET's columns and kept the first that appeared
    anywhere in the text, so which field a sentence "meant" depended on the
    order of the columns rather than the order of the words. Executed at the
    commit before this one, with columns `region, revenue, headcount`::

        first match in "headcount and revenue" -> revenue
        first match in "revenue and headcount" -> revenue

    Both wrong the same way, and a scatter plot built from the same rule put
    its axes in dataset order however the user phrased it. Ties go to the
    longer name, so `net_revenue` beats `revenue` at the same offset instead of
    the caller's iteration order deciding it.
    """
    lowered = (text or "").lower()
    if not lowered:
        return []
    found: list[tuple[int, int, str]] = []
    for name in names:
        if not name:
            continue
        offsets = [lowered.find(t) for t in _terms_for(name)]
        offsets = [o for o in offsets if o >= 0]
        if not offsets:
            continue
        found.append((min(offsets), -len(name), name))
    return [name for _at, _neg, name in sorted(found)]


def first_mentioned(text: str, names: Iterable[str]) -> Optional[str]:
    """The first of `names` this text mentions, or None."""
    ordered = mentions_in_order(text, names)
    return ordered[0] if ordered else None


def _mention_offsets(text: str, names: Iterable[str]) -> dict[str, int]:
    """Where each of `names` is first mentioned. Same terms as the order rule."""
    lowered = (text or "").lower()
    out: dict[str, int] = {}
    for name in names:
        if not name:
            continue
        offsets = [lowered.find(t) for t in _terms_for(name)]
        offsets = [o for o in offsets if o >= 0]
        if offsets:
            out[name] = min(offsets)
    return out


#: A BARE number: a threshold, a cut-off, a count. Not a digit glued to a word,
#: because `R0004` and `bench2` are names, not quantities.
_BARE_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?![\w.])")

#: The shortest value worth matching, taken from the chat route's own entity
#: filter (`len(term) >= 3`) rather than invented here, so one rule governs
#: what counts as naming a value in both places.
_MIN_VALUE_CHARS = 3


def literals_in(
    text: str, values: Iterable[str] = (), *, ignore: Iterable[str] = ()
) -> list[tuple[str, int]]:
    """`(literal, offset)` for every LITERAL this text states.

    A literal is a bare number, or one of `values` — the vocabulary the data
    itself holds, which the profile carries as a column's `levels`. Both are
    things a user compares a field TO. `ignore` is the literals the caller can
    actually consume (a year inside a range it will apply), because a literal
    the harness uses is not evidence of anything left undone.

    Offsets are returned because WHERE a literal sits is the only deterministic
    signal available for what it constrains; see `constrained_mentions`.
    """
    lowered = (text or "").lower()
    if not lowered:
        return []
    skip = {str(i).lower() for i in ignore}
    found: list[tuple[str, int]] = []
    for match in _BARE_NUMBER.finditer(lowered):
        if match.group(0) not in skip:
            found.append((match.group(0), match.start()))
    for value in values:
        token = str(value or "").strip()
        if len(token) < _MIN_VALUE_CHARS or token.lower() in skip:
            continue
        at = re.search(r"\b" + re.escape(token.lower()) + r"\b", lowered)
        if at:
            found.append((token, at.start()))
    return sorted(found, key=lambda pair: pair[1])


def constrained_mentions(
    text: str, names: Iterable[str], literals: Iterable[tuple[str, int]]
) -> dict[str, str]:
    """`{field: literal}` for fields this text CONSTRAINS instead of CHOOSING.

    **Nothing distinguished the two, so every mention was a choice**, and that
    is why getting precedence right made constraint follow-ups wrong: a turn of
    "now only where X is above 0.8" resolved X as `current_explicit` and drew a
    chart OF X, unfiltered, whose bars sat below the threshold the user had
    just set. "only the walnut ones" put the row-id column on the x axis.

    THE RULE IS POSITIONAL AND THERE IS NO WORD LIST. A literal is something a
    field is compared to, so the field mention beside it is under a comparison,
    not under selection:

      * a NUMBER constrains the nearest mention in either direction. A number
        is never a thing to plot, so whichever field sits closest to it is the
        one being measured against it.
      * a VALUE constrains only a mention that FOLLOWS it. "the lever
        escapements" is a subset named by an adjective; "by escapement ...
        lever" names the axis first and the filter second, and those two must
        not collapse into the same answer.

    What this deliberately does NOT do is decide what the constraint MEANS.
    `only the walnut ones` and `drop the walnut ones` are the same literal in
    the same position, and no deterministic reading separates include from
    exclude. The caller therefore reports the literal rather than applying it —
    the relaxation is from silent to spoken, not from refused to applied.
    """
    offsets = _mention_offsets(text, names)
    if not offsets:
        return {}
    out: dict[str, str] = {}
    for literal, at in literals:
        numeric = bool(_BARE_NUMBER.fullmatch(literal))
        reachable = {
            name: pos for name, pos in offsets.items() if numeric or pos > at
        }
        if not reachable:
            continue
        # ponytail: nearest mention only, with no distance ceiling. A chat turn
        # is one clause; a rule that suppressed EVERY mention broke a first-turn
        # "chart A where B over n" by dropping A as well.
        nearest = min(reachable, key=lambda name: abs(reachable[name] - at))
        out.setdefault(nearest, literal)
    return out


def axes_in_order(
    current: str,
    prior: str,
    candidates: Iterable[str],
    *,
    count: int = 2,
    exclude: Iterable[str] = (),
) -> list[str]:
    """The `count` axes this conversation named, in the order it named them.

    THE FOURTH COPY IS WHY THIS IS A FUNCTION. `mentions_in_order` replaced
    three copies of the ordering rule and a fourth survived, in the heatmap
    branch, which read `categorical[0], categorical[1]` in DATASET order —
    so "heat map of X by A and B" and "... by B and A" drew the same picture
    over two columns the user never named, on both axes, under a confident
    title. It was invisible because neither Gate-2 domain drew a heatmap.

    Both multi-axis branches (scatter, heatmap) now come through here, so a
    fifth copy has to be written deliberately rather than by not noticing this
    one. `candidates` is already filtered to what the caller can draw; the
    mentioned ones come first, in the TEXT's order, and the rest fill up.
    """
    candidates = list(candidates)
    blocked = {str(n) for n in exclude}
    mentioned = mentions_in_order(
        current, [c for c in candidates if c not in blocked]
    ) or mentions_in_order(prior, candidates)
    axes: list[str] = []
    for name in list(mentioned) + list(candidates):
        if name and name not in axes:
            axes.append(name)
        if len(axes) >= count:
            break
    return axes


def resolve_mention(
    current: str, prior: str, names: Iterable[str], *, exclude: Iterable[str] = ()
) -> tuple[Optional[str], str]:
    """`(name, how)` under the same precedence, for a field the user named.

    A prior turn is consulted only for a slot THIS turn left empty. That is the
    half that keeps a follow-up useful — "now as a line graph" still knows
    which timeframe — and the half that stops it being wrong, because a field
    the user just typed can no longer lose to one they typed a minute ago.

    `exclude` is `constrained_mentions`: fields THIS turn names under a
    comparison. They are dropped from this turn's choices and from nowhere
    else, so "now only where X is above 0.8" keeps the previous chart's field
    instead of becoming a chart OF X — the prior turn's meaning is untouched.
    """
    names = list(names)
    blocked = {str(n) for n in exclude}
    found = first_mentioned(current, [n for n in names if n not in blocked])
    if found:
        return found, CURRENT_EXPLICIT
    found = first_mentioned(prior, names)
    if found:
        return found, PRIOR_EXPLICIT
    return None, INFERRED_DEFAULT


def render_form(
    requested: str, supported: Iterable[str], *, default: str = DEFAULT_FORM
) -> tuple[str, Optional[str]]:
    """`(form to draw, the form that was asked for and cannot be drawn)`.

    `supported` is required and has no default: a renderer that cannot state
    what it draws is the condition this function exists to end. The second
    element is None on every path where nothing was lost — including the empty
    request, which is what an ordinary measurement block carries and which must
    never be reported as a downgrade.
    """
    want = (requested or "").strip()
    want = ALIASES.get(want, want)
    if not want or want == default:
        return default, None
    if want in set(supported):
        return want, None
    return default, want
