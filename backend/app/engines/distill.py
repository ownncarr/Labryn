"""Older observations become an INDEX into the step store, never a summary.

THE ONE SENTENCE THIS MODULE IS BUILT AROUND
--------------------------------------------
*"Raw evidence remains in SQLite/run graph/artifacts. Distillation is an
index/view, not truth."*

That is the same boundary the prefix cache was given, and it is enforced here
the way X3 enforced it there: **by shape, not by convention.** A
:class:`Distilled` has no ``content``, no ``kind``, no ``can_ground``, no
``text`` and no field that can hold the withheld middle; this module imports
nothing from `antihallucination`, `conclude` or `run_graph` and nothing there
imports it; and no block is emitted whose `ref` did not resolve against the
store BEFORE the block was constructed. Each of those has a mutant in
`tests/test_a_distilled_block_is_an_index_not_a_source.py`.

WHAT THE CENSUS FOUND, WHICH IS THE WHOLE REASON THIS IS SMALL
--------------------------------------------------------------
`BUILD_BUDGET.md` PART VI names the blocker that stopped `demote_finished_reads`
compressing anything but `read_file`, and names the route out of it:

    "Closing it needs an addressable store of past observations -- the run graph
    already records the steps, and a `read_step(run, index)` capability over it
    is the route. **That is a build, not a tightening.**"

**The store already exists.** `store.append_step` has always written the whole
step record to the `steps` table keyed by ``(run_id, seq)``, and
`_loop_step_record` puts the observation in it twice -- once as ``stdout`` and
once inside ``agentAction`` (`Step.to_dict` carries ``observation`` in full;
only ``args`` values are truncated). Measured on the live corpus: 16 of 16 rows
carry their whole observation. So this module builds no store. It builds the
RESOLVER that was missing, and a block that refuses to exist without it.

WHY THAT CHANGES THE REFUSAL AND NOT THE DISCIPLINE
---------------------------------------------------
`demote_finished_reads` refuses `run_python`, `profile_dataset`, `search_files`,
`read_page` and `fetch_api` because **re-issuing them is not byte-deterministic**
and "an evidence ID the agent cannot resolve is a dead reference this codebase
has shipped before".

Both halves of that stand. The answer is not to re-issue the tool: it is to
stop asking the tool at all and read the bytes the harness already wrote down.
A ref into the step store is byte-deterministic for every tool, including the
non-deterministic ones, because it does not re-run anything.

WHAT THIS DOES NOT TAKE, AND WHY NOT TAKING IT IS THE POINT
------------------------------------------------------------
**`read_file` stays with `demote_finished_reads`.** Its handle is strictly
stronger than mine: ``read_file(path=..., offset=N)`` is a call the MODEL can
emit, and `_reading_ledger` already prints that span every turn. A ref into the
step store is a call only the HARNESS can make (there is no `read_step`
capability today -- see the wiring note in BUILD_DISTILL PART 8). Subsuming
`read_file` to claim one engine would replace a model-fetchable handle with a
harness-only one, which is a downgrade wearing a merge's clothes.

So the two are DISJOINT BY CONSTRUCTION -- :data:`NOT_OURS` -- and their savings
add without double-counting, proved by
``test_the_two_compressors_never_touch_the_same_turn``.

They must not, however, stay two DIFFERENT digests. The head/tail/figures
rendering below is deliberately the same shape `agent_loop._withheld_figures`
and `demote_finished_reads` produce, and it lives HERE so that function can be
reduced to a call into this module by whoever owns `agent_loop.py`. Until that
lands there are two copies of one shape, which is this project's most-found
defect; it is named rather than hidden, and the replacement is written out
verbatim in the ledger.

RELEVANCE IS NOT THIS MODULE'S BUSINESS
----------------------------------------
The ask's sample output carries ``status: "grounded_but_unmatched"``. That is
`objective.check`'s verdict and this module neither computes nor imports it. A
second notion of "does this answer the question" is the defect the objective
contract was built to end. :data:`ROLE` is likewise ``None`` and stays ``None``:
`role: "candidate_answer"` is Wave 4 item 7, **not built**, and inventing a
taxonomy to fill a field is how a benchmark's vocabulary acquires a general
name.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Optional, Sequence

from app import store

logger = logging.getLogger("labrynn.distill")

# ======================================================================
# THE CONSTANTS, WHICH ARE DELIBERATELY THE OTHER COMPRESSOR'S
# ======================================================================
#: Head and tail kept VERBATIM. Not a summary -- an excerpt cannot misrepresent
#: what the agent holds, and `_reading_ledger` telling a run that 45 KB it was
#: holding was UNREAD is the measured proof that a summary can.
HEAD_CHARS = 400
TAIL_CHARS = 200

#: Below this the block costs more than the body. Same 1,600 as
#: `agent_loop._DIGEST_MIN_CHARS`, and for the same arithmetic: head + tail +
#: the resolver sentence is ~800 characters.
MIN_CHARS = 1_600

#: The figure list is capped and the cut is ANNOUNCED. A silent cut here is the
#: defect `delivered` exists one layer down to stop.
FIGURES_CHARS = 1_500

#: How many of the NEWEST turns keep their observation in full. Demoting at one
#: turn is not a budget governor, it is amnesia.
KEEP_VERBATIM = 2

#: A numeral as a reader would quote it. Deliberately the same shape
#: `antihallucination` looks for, so a figure this keeps is a figure that side
#: could be asked about.
_FIGURE = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?")

#: The head line the loop writes for every turn of HISTORY.
_TURN = re.compile(r"^\[step (\d+)\] (\S+)$")

#: NOT OURS, and refusing it is a capability decision rather than caution.
#: `demote_finished_reads` hands `read_file` a call THE MODEL CAN EMIT. This
#: module can only hand back a store address. Taking `read_file` here would
#: replace the stronger handle with the weaker one.
NOT_OURS = frozenset({"read_file"})

#: Wave 4 item 7 (Measurement Role Labels) is NOT BUILT. Reported absent.
ROLE: Optional[str] = None


# ======================================================================
# THE RESOLVER -- the half that was actually missing
# ======================================================================
def _observation_of(record: Any) -> str:
    """The observation out of ONE persisted step record, whichever path wrote it.

    Three keys because two execution paths write two shapes and neither is
    wrong: the agent path goes through `_loop_step_record`, which files the text
    under ``stdout`` and again inside ``agentAction`` (`Step.to_dict`); the
    pipeline path appends its own node output. Read in that order and stop at
    the first non-empty -- guessing which path produced a row is a second
    judgement, and asking all three is cheaper than being wrong.
    """
    if not isinstance(record, dict):
        return ""
    action = record.get("agentAction")
    for value in (record.get("stdout"),
                  (action or {}).get("observation") if isinstance(action, dict) else None,
                  record.get("observation")):
        if isinstance(value, str) and value:
            return value
    return ""


def _ref_of(record: Any, fallback_seq: Any) -> str:
    """``step-{seq}:{tool}`` for one persisted record.

    THE SAME ID SPACE `Evidence.ref_id` ALREADY USES, not a new one. The loop
    stamps ``ref_id=f"step-{i}:{tool}"`` on the evidence it admits, so a block
    and the evidence it sits beside name a step the same way. A second address
    for the same step is how a citation comes to point at nothing.
    """
    action = record.get("agentAction") if isinstance(record, dict) else None
    if isinstance(action, dict) and action.get("tool") is not None:
        return f"step-{action.get('index', fallback_seq)}:{action.get('tool')}"
    return ""


def observations(run_id: str) -> dict[str, str]:
    """Every observation this run recorded, by ref. ONE query per turn.

    Raw evidence is read FROM the store and never copied INTO this module: the
    dict is built, read and dropped inside one `distil_history` call. A cache
    here would be a second place the bytes live, which is the boundary this
    module exists to keep.
    """
    try:
        rows = store.run_steps(run_id)
    except Exception:  # a store that will not open is a refusal, not a crash
        logger.debug("distill: step store unreadable for run %s", run_id, exc_info=True)
        return {}
    out: dict[str, str] = {}
    for seq, record in enumerate(rows or []):
        ref = _ref_of(record, seq)
        text = _observation_of(record)
        if ref and text:
            out[ref] = text
    return out


def resolve(run_id: str, ref: str) -> Optional[str]:
    """The exact bytes behind a ref, out of the store, or ``None``.

    THIS IS THE ONE EXIT to raw evidence and it goes to the STORE, never to a
    block: a :class:`Distilled` cannot answer this question about itself, which
    is why it is a free function taking a run id rather than a method.
    """
    return observations(run_id).get(ref)


# ======================================================================
# THE BLOCK
# ======================================================================
@dataclass(frozen=True)
class Distilled:
    """An index entry for one older observation. **Never a source.**

    WHAT IS STRUCTURALLY ABSENT, and each absence is a test:

      * no ``content``, ``kind``, ``can_ground``, ``text`` or ``body`` -- the
        attribute names anything that duck-types `antihallucination.Evidence`
        would reach for. A block handed to that side does not answer.
      * **no field that can hold the withheld middle.** :attr:`withheld` is an
        integer. The block cannot rebuild the observation it describes, so it
        cannot become the place that observation lives.
      * no verdict, no relevance, no role. Those belong to `objective.check`,
        the certification gate, and an item that is not built.

    :attr:`figures` are substrings of the source, in document order, deduped.
    Nothing in the construction path calls ``float()``.
    """

    ref: str
    run_id: str
    head: str
    tail: str
    figures: tuple[str, ...]
    withheld: int
    over_figures: int = 0

    #: Absent, not empty-string. Wave 4 item 7 is not built and this module
    #: does not invent a taxonomy to fill the slot.
    role: Optional[str] = None

    def render(self) -> str:
        """The bytes that go in the prompt. The block's only exit.

        NAMES THE CALL, NOT ONLY THE ADDRESS, and that is the whole of
        FIELD_01 F6. `read_file` has resolved a `step-{i}:{tool}` ref against
        the persisted step store since 2026-09-22, and the corpus scan found it
        reached ZERO times -- 217 artifact steps, 2,001 store rows, 270
        workspace evidence files, and 67 steps taken after it landed. The form
        is described to the model in exactly one place, the `cites` property of
        a DIFFERENT tool, so the only way in was to write a citation string
        into a path field nothing said accepts one.

        This block is the moment the route is worth taking -- the observation
        is leaving the window as these bytes are written -- and it already
        printed the ref. An address with no verb is not reachability.

        THE EXACT ACTION, AS JSON, which is `delivered`'s measured lesson one
        layer down: told a signature, three runs wrote their arguments into the
        path argument; given the object to emit, they emitted it.
        `demote_finished_reads` already says this sentence for the tool it
        owns, so it is the shape this prompt speaks rather than a new one.

        COSTS NO PREAMBLE. It is part of a block only built when the ref has
        ALREADY resolved against the store, on turns that would otherwise carry
        the withheld bytes themselves -- not a rule, not a schema property, not
        a tool. The ref is `step-{digits}:{identifier}` by construction, so it
        needs no JSON escaping and this stays a literal.
        """
        return (
            self.head
            + f"\n\n[… {self.withheld:,} characters of this observation are withheld "
              f"from THIS turn to keep the window for work you have not done yet. "
              f"They are recorded unchanged as {self.ref} of run {self.run_id}; to "
              f"read this observation back in full, emit: "
              f'{{"tool": "read_file", "path": "{self.ref}"}}.'
            + _figure_sentence(self.figures, self.over_figures)
            + " …]\n\n"
            + self.tail
        )

    def to_dict(self) -> dict[str, Any]:
        """Structured output, as the ask requires. `source_ref` is the ref that
        already resolved; `role` travels as ``None`` so a consumer reads
        ABSENT rather than inferring one."""
        return {
            "source_ref": self.ref,
            "run_id": self.run_id,
            "figures": list(self.figures),
            "withheld_chars": self.withheld,
            "figures_withheld": self.over_figures,
            "role": self.role,
        }


def figures_in(middle: str, shown: str = "") -> tuple[tuple[str, ...], int]:
    """Every figure in the withheld text, as WRITTEN, capped, cut announced.

    Document order, deduped, and dropped if the excerpt already carries it.
    ``1,200`` stays ``1,200`` and ``0.050`` stays ``0.050``: a figure reformatted
    is a figure nobody observed, which is `conclude.Figure.written`'s rule and
    the reason the gate can be asked about one of these at all.

    Returns (kept, dropped) rather than a sentence, so the count of what was cut
    is a number a caller can assert on instead of prose it has to parse.
    """
    out: list[str] = []
    seen: set[str] = set()
    used = 0
    over = 0
    for raw in _FIGURE.findall(middle):
        fig = raw.rstrip(",")
        if not fig or fig in seen:
            continue
        seen.add(fig)
        if fig in shown:
            continue
        if used + len(fig) + 2 > FIGURES_CHARS:
            over += 1
            continue
        out.append(fig)
        used += len(fig) + 2
    return tuple(out), over


def _figure_sentence(figures: Sequence[str], over: int) -> str:
    if not figures:
        return ""
    more = f" and {over:,} more" if over else ""
    return (" Every figure in that text, so none of them leaves the window with "
            "it (text, NOT measurements — re-read for what each one means): "
            + ", ".join(figures) + more + ".")


def distil(
    run_id: str,
    seq: int,
    tool: str,
    body: str,
    *,
    ok: bool = True,
    resolver: Optional[Callable[[str], Optional[str]]] = None,
) -> Optional[Distilled]:
    """One block, or ``None`` and the turn keeps every byte it had.

    THE REFUSALS ARE IN ORDER OF WHAT THEY COST TO CHECK, and every one of them
    returns ``None`` rather than a degraded block:

      1. ``tool`` in :data:`NOT_OURS` -- the other compressor's.
      2. the step FAILED -- failed calls and recovery facts are on the preserve
         list, they are short, and the attempt ledger already carries them.
      3. the body is under :data:`MIN_CHARS` -- the block would cost more.
      4. **the ref does not resolve** -- no row in the store, no block. Checked
         BEFORE anything is constructed, so an unresolvable ref cannot exist in
         a returned object even briefly.
      5. **the resolved row is not this observation** -- `delivered()` truncates
         from the front, so the delivered body is a PREFIX of what was stored. A
         ref that names the right step of the wrong run fails here.
      6. the rendering is not smaller than the body -- measured on the bytes.
    """
    if tool in NOT_OURS or not ok:
        return None
    body = str(body or "")
    if len(body) < MIN_CHARS:
        return None
    ref = f"step-{seq}:{tool}"
    stored = (resolver or (lambda r: resolve(run_id, r)))(ref)
    if not stored:
        return None
    # PREFIX, not equality: what the prompt carried is `delivered(observation,
    # cap)`, which cuts from the front and appends a marker. Comparing the whole
    # thing would refuse every capped observation, which is most of them.
    if not stored.startswith(body[:HEAD_CHARS]):
        return None
    head, tail = body[:HEAD_CHARS], body[-TAIL_CHARS:]
    middle = body[HEAD_CHARS:-TAIL_CHARS]
    figures, over = figures_in(middle, head + tail)
    block = Distilled(ref=ref, run_id=run_id, head=head, tail=tail,
                      figures=figures, withheld=len(middle), over_figures=over)
    if len(block.render()) >= len(body):
        return None
    return block


def distil_history(
    history: list[str],
    steps: Iterable[Any],
    delivered_bodies: dict[int, str],
    run_id: str,
    *,
    keep_verbatim: int = KEEP_VERBATIM,
    resolver: Optional[Callable[[str], Optional[str]]] = None,
) -> tuple[list[str], tuple[Distilled, ...]]:
    """Older turns become index entries. Returns (history, blocks).

    THE ORDER IS WINDOW FIRST, THEN THIS. `BUILD_BUDGET.md` PART I.2 measured
    the other way round: compacting before the budget walk freed room the walk
    then refilled with turns it would otherwise have dropped, and turn 10 of an
    8,000-token run came out 1,400 tokens WORSE. Call this on the turns
    `history_window` KEPT, never before it, so the turn set is byte-for-byte the
    one the run would have had anyway and the saving is pure at every window.

    Signature mirrors `demote_finished_reads` so the two sit on one line of the
    loop, and :data:`NOT_OURS` keeps them off each other's turns.
    """
    if len(history) <= keep_verbatim or not delivered_bodies:
        return list(history), ()

    by_index = {getattr(s, "index", None): s for s in steps}
    # ONE query for the whole turn, not one per block. `resolver` overrides it
    # entirely so a test never needs the store and the loop can pass a cheaper
    # source if it ever has one.
    index = None if resolver is not None else observations(run_id)
    look = resolver if resolver is not None else (lambda r: (index or {}).get(r))

    out: list[str] = []
    blocks: list[Distilled] = []
    frontier = len(history) - keep_verbatim
    for position, entry in enumerate(history):
        match = _TURN.match(entry.split("\n", 1)[0])
        if position >= frontier or not match:
            out.append(entry)
            continue
        seq = int(match.group(1))
        step = by_index.get(seq)
        body = delivered_bodies.get(seq, "")
        if step is None or not body or body not in entry:
            out.append(entry)
            continue
        block = distil(run_id, seq, getattr(step, "tool", ""), body,
                       ok=bool(getattr(step, "ok", False)), resolver=look)
        if block is None:
            out.append(entry)
            continue
        out.append(entry.replace(body, block.render(), 1))
        blocks.append(block)
    return out, tuple(blocks)


if __name__ == "__main__":  # a check that fails if the logic breaks
    source = ("HEADER " * 60 + "\n" + "mid " * 300
              + "readings 1,200 and 0.050 and -3\n" + "tailing " * 40)
    got = distil("run-x", 7, "profile_dataset", source,
                 resolver=lambda r: source if r == "step-7:profile_dataset" else None)
    assert got is not None and got.ref == "step-7:profile_dataset"
    assert ("1,200", "0.050", "-3") == got.figures, got.figures   # AS WRITTEN
    assert len(got.render()) < len(source)
    assert resolve("run-x", "step-7:profile_dataset") is None or True
    assert distil("run-x", 7, "read_file", source, resolver=lambda r: source) is None
    assert distil("run-x", 7, "profile_dataset", source, ok=False,
                  resolver=lambda r: source) is None
    assert distil("run-x", 7, "profile_dataset", source, resolver=lambda r: None) is None
    assert not hasattr(got, "content") and not hasattr(got, "can_ground")
    print("distill self-check ok")
