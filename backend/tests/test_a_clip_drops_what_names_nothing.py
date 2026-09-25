"""A clipped ask keeps what it NAMES, wherever in the ask that sits.

WHY THIS SUITE EXISTS, AND WHY IT IS THE THIRD ONE. `continuity_context` has
to fit an ask into `CONTINUITY_CHARS`, and it has now chosen what to drop by
POSITION twice, wrongly, in opposite directions -- both measured by AGENT 1 at
6 of 6 with zero overlap:

  * head-only (`ask[:CONTINUITY_CHARS]`) lost a 509-character ask's closing
    *"exclude every batch whose soak_hours is below 24"*; the follow-up filed
    `constraints: []` on 3 of 3 replicates.
  * head-and-tail lost a 752-character ask whose requirement sat in the
    MIDDLE, and spent the tail budget it had bought on *"thanks again for
    turning this round so quickly for us."*

So the premise the second fix was built on -- *an ask names its subject first
and its constraints last* -- is false, and the courtesy is what actually sits
last. The clip now ranks sentences by what they NAME (a token carrying a digit
or an underscore: a field, a file, a threshold, a year) and, at equal
evidence, by cost. `test_head_clipping_and_middle_elision_each_lose_a_position`
below re-derives all three clips side by side so the choice stays measured
rather than remembered.

GATE 2. Two domains sharing no vocabulary: KELP, a cutter's landing sheet, and
ESPALIER, a trained-fruit wall book. Grepped across `ledgers/`, `app/`,
`tests/` and `scripts/` before use -- kelp, frond, holdfast, stipe_, espalier,
cordon, rootstock, scion: 0 hits each, and neither is among the ~80 domains
this effort has spent. Every ask carries a DISTRACTOR numeric field the
requirement does not name, so a clip that simply kept the first numeric thing
it saw would pass the retention assertions for the wrong reason and fail
`test_the_distractor_is_not_what_survived`.
"""
from __future__ import annotations

import ast
import inspect
import re

import pytest

from app.engines import objective
from app.engines.objective import (
    CONTINUITY_ASKS, CONTINUITY_CHARS, continuity_context,
)

MARKER = "[...]"


class Domain:
    def __init__(self, name, measured, distractor, field, requirement,
                 subject, filler, follow_up):
        self.name = name
        self.measured = measured
        self.distractor = distractor
        self.field = field
        self.requirement = requirement
        self.subject = subject
        self.filler = filler
        self.follow_up = follow_up

    def __repr__(self):
        return self.name

    def ask(self, where: str) -> str:
        """The same five sentences; only the requirement moves."""
        s, f, r = self.subject, self.filler, self.requirement
        if where == "head":
            parts = [r, s, f[0], f[1], f[2]]
        elif where == "middle":
            parts = [s, f[0], r, f[1], f[2]]
        elif where == "tail":
            parts = [s, f[0], f[1], f[2], r]
        else:  # pragma: no cover - a typo in a parametrisation
            raise ValueError(where)
        return " ".join(parts)


KELP = Domain(
    name="kelp",
    measured="frond_kg",
    distractor="stipe_len_cm",
    field="holdfast_score",
    requirement="Leave out every cut whose holdfast_score is below 4.",
    subject="Total the frond_kg landed for each bed on the autumn cuts, and "
            "put the stipe_len_cm mean beside it so the two can be read "
            "together.",
    filler=[
        "Work from the cutter sheets the crews hand in at the end of each "
        "run, not from the tally book, because the tally book is rewritten "
        "at the end of the month and we have been caught out by that before.",
        "Keep the ordering stable between runs so the sheet can be diffed "
        "against the one we sent out last time without the whole thing "
        "lighting up as changed.",
        "Send it over as a table when you have it, and thanks again for "
        "turning this round so quickly for us.",
    ],
    follow_up="Now break that down by crew as well.",
)

ESPALIER = Domain(
    name="espalier",
    measured="scion_yield_g",
    distractor="cordon_len_cm",
    field="rootstock_vigour",
    requirement="Drop any tree whose rootstock_vigour is under 3.",
    subject="Give me the mean scion_yield_g for each wall aspect across the "
            "summer pickings, with the cordon_len_cm average alongside it so "
            "we can see both at once.",
    filler=[
        "Take the numbers from the picking cards the pickers fill in at the "
        "wall, rather than from the orchard ledger, since the ledger is only "
        "written up once a season and it has been wrong twice now.",
        "Hold the row order steady between runs so the sheet can be compared "
        "with the one from the previous season without every line appearing "
        "to have moved.",
        "Let me have it as a table whenever it is ready, and thank you again "
        "for fitting this in at such short notice.",
    ],
    follow_up="Now split that by picker as well.",
)

DOMAINS = [KELP, ESPALIER]
WHERE = ["head", "middle", "tail"]


# --------------------------------------------------------------------------
# The two clips this one replaces, kept executable so the comparison in the
# module docstring is re-derived on every run instead of quoted from a ledger.
# --------------------------------------------------------------------------
def head_clip(ask: str) -> str:
    return ask[:CONTINUITY_CHARS].rstrip()


def middle_elide(ask: str) -> str:
    room = CONTINUITY_CHARS - 7
    return ask[:room // 2].rstrip() + " [...] " + ask[-(room - room // 2):].lstrip()


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
@pytest.mark.parametrize("where", WHERE)
def test_the_requirement_survives_wherever_it_sits(d, where):
    """THE REGRESSION. Head, middle and tail -- the third of which the fix
    this replaces was never tested against.

    *Mutant:* any clip that reads a character offset. Each of the two shipped
    ones passes two of these three rows and fails the other.
    """
    ask = d.ask(where)
    assert len(ask) > CONTINUITY_CHARS, (
        "the fixture no longer exceeds the clip, so this proves nothing")
    out = continuity_context([ask])
    assert d.field in out, (
        f"the requirement sat in the {where} of the ask and the clip deleted "
        f"it; the follow-up then files a contract without the only thing the "
        f"user insisted on, and the gate certifies the run against it")


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
@pytest.mark.parametrize("where", WHERE)
def test_the_subject_survives_too(d, where):
    """A clip that kept only what looks like a FILTER would be a lexicon with
    a shrug. The quantity the ask is about names something too, and a
    follow-up that says *"now by crew as well"* needs it."""
    out = continuity_context([d.ask(where)])
    assert d.measured in out


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
@pytest.mark.parametrize("where", WHERE)
def test_what_went_named_nothing(d, where):
    """NON-VACUITY WITH A DIRECTION. Something must be dropped -- otherwise
    the assertions above hold because nothing was clipped -- and everything
    dropped must be a sentence that named nothing.

    Note what this does NOT assert, because it is not true and the ledger says
    so: the closing courtesy is not guaranteed to be the casualty. It names
    nothing, so it is eligible, but it is also short, and at equal evidence
    the cheapest sentence wins. What is guaranteed is the direction -- no
    sentence naming a field or a value is ever given up for one that names
    neither."""
    ask = d.ask(where)
    out = continuity_context([ask])
    assert MARKER in out, "nothing was clipped, so this suite proves nothing"
    sentences = [s.strip() for s in re.split(r"(?<=[.!?]) ", ask) if s.strip()]
    dropped = [s for s in sentences if s not in out]
    assert dropped, "the marker is there but every sentence survived"
    for s in dropped:
        assert not objective._CLIP_NAMED.findall(s), (
            f"a sentence naming something was dropped: {s!r}")


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_the_distractor_is_not_what_survived(d):
    """The distractor is a second numeric field in the SUBJECT sentence, so it
    rides along legitimately. What must not happen is the requirement's field
    losing to it: a clip that ranked by 'first numeric thing' would keep the
    subject sentence and drop the requirement, which is the failure this whole
    suite is about."""
    out = continuity_context([d.ask("middle")])
    assert d.distractor in out and d.field in out


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
@pytest.mark.parametrize("where", WHERE)
def test_the_bound_did_not_move(d, where):
    """The fix is bought from the sentence that names nothing, never from the
    budget. If this fails, the 322-tokens-at-the-ceiling measurement in
    BUILD_CONTINUITY2 stops being true and its budget argument needs
    re-taking."""
    body = continuity_context([d.ask(where)]).split("\n", 1)[1]
    assert len(body) <= CONTINUITY_CHARS + 8, (
        f"clipped body is {len(body)} against a {CONTINUITY_CHARS} bound")


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_the_order_of_the_ask_is_not_rearranged(d):
    """Sentences are RANKED to choose them and then put back. A context that
    presents the ask out of order is a context that reads as the user having
    said things in an order they did not."""
    ask = d.ask("middle")
    out = continuity_context([ask])
    kept = [s for s in (d.subject, d.requirement) if s in out]
    assert len(kept) == 2
    assert out.index(d.subject) < out.index(d.requirement)


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_head_clipping_and_middle_elision_each_lose_a_position(d):
    """THE MEASUREMENT, RE-DERIVED IN CI rather than remembered from a ledger.

    Both shipped clips select on position and each is wrong on a third of the
    positions, in opposite thirds. If a future edit makes this test's own
    mutants pass, the fixture has stopped exercising the defect and the suite
    is decoration."""
    shipped, head, middle = 0, 0, 0
    for where in WHERE:
        ask = d.ask(where)
        shipped += d.field in continuity_context([ask])
        head += d.field in head_clip(ask)
        middle += d.field in middle_elide(ask)
    assert shipped == 3
    assert head == 2 and middle == 2, (
        f"head={head} middle={middle}: the two position clips are supposed to "
        f"fail one position each, so the fixture no longer separates them")


def test_a_requirement_that_names_nothing_still_beats_filler_that_names_nothing():
    """THE RESIDUE, PINNED RATHER THAN CLAIMED ABSENT. When a requirement
    names neither a field nor a value the evidence rule is silent, and all
    that is left is cost. This is the weakest part of the clip and it is a
    heuristic, not a proof -- so the case it was measured on is kept, and if a
    future change breaks it the ledger's honesty about the residue has to
    change with it."""
    ask = (
        "Give me the mean scion_yield_g for each wall aspect across the "
        "summer pickings. "
        "Take the numbers from the picking cards the pickers fill in at the "
        "wall, rather than from the orchard ledger, since the ledger is only "
        "written up once a season and it has been wrong twice now. "
        "Hold the row order steady between runs so the sheet can be compared "
        "with the one from the previous season without every line appearing "
        "to have moved. "
        "Let me have it as a table whenever it is ready, and thank you again "
        "for fitting this in at such short notice. "
        "Only count the trees that were passed as sound at the spring "
        "inspection."
    )
    assert len(ask) > CONTINUITY_CHARS
    out = continuity_context([ask])
    assert "passed as sound" in out


def test_a_short_ask_is_untouched():
    """The common case -- 92.6% of the recorded corpus -- must not grow a
    marker or lose a sentence."""
    short = "Total the ends for each sheet in January, ignoring draws under six."
    assert len(short) <= CONTINUITY_CHARS
    out = continuity_context([short])
    assert short in out and MARKER not in out


@pytest.mark.parametrize("d", DOMAINS, ids=repr)
def test_turn_twenty_pays_what_turn_four_pays(d):
    """THE BOUND, with LONG asks rather than short ones.

    `test_the_context_a_full_conversation_pays_for_is_bounded` asserts this
    for ordinary asks. The clip is the part that could have made a long
    conversation cost more than a short one, so it is asserted here on the
    asks that actually go through the clip."""
    from app.engines.llm.budget import estimate_tokens

    header = "CONTEXT THE REQUEST ASSUMES:\n"
    # Same shape and same length every turn, so the only thing that could move
    # the number is the context GROWING with the conversation.
    session = [d.ask("middle") + f" (ask {i:02d})" for i in range(20)]
    at_four = estimate_tokens(header + continuity_context(session[:4]))
    at_twenty = estimate_tokens(header + continuity_context(session))
    assert at_four == at_twenty, (at_four, at_twenty)
    assert len(continuity_context(session)) <= (
        CONTINUITY_ASKS * (CONTINUITY_CHARS + 8) + 64)


def test_the_clip_has_no_vocabulary_in_it():
    """THE LEXICON GUARD, mechanical, because this problem keeps attracting a
    word list and two have already been deleted here.

    The two patterns the clip ranks on must contain no letter that is not part
    of a regex escape, and `_elide` itself must hold no string literal other
    than its marker and its separators. A pleasantry list, a constraint-verb
    list or a stop-word list cannot be added without failing this."""
    for pattern in (objective._CLIP_SENTENCE.pattern,
                    objective._CLIP_NAMED.pattern):
        bare = re.sub(r"\\.", "", pattern)
        assert not re.search(r"[A-Za-z]", bare), pattern

    tree = ast.parse(inspect.getsource(objective._elide).strip())
    body = tree.body[0].body
    literals = [
        node.value for node in ast.walk(ast.Module(body=body[1:], type_ignores=[]))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    assert set(literals) <= {"[...]", " ", ""}, literals
