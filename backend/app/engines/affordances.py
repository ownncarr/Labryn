"""What can be done RIGHT NOW, given what this workspace actually contains.

Why this exists
---------------
Measured over 183 recorded steps: the agent is offered 26 tools on every turn
and has ever called nine. Twelve have been called ZERO times — `summarise`,
`list_files`, `search_files`, `edit_file`, `transform_data`, `test_precedence`,
`fetch_source`, `open_page`, `read_document`, `fetch_api`, `design_pipeline`,
`publish_signal` — while sitting in the system prompt on all 183 of them. So the
system prompt's static tool list is not the fix for this; it IS the thing that
demonstrably does not work. A list of 26 capabilities that is identical on turn
1 of an empty workspace and turn 40 of a workspace holding three models, an API
key and a data dictionary tells the model nothing about which of the 26 is
reachable, and it reads as furniture.

This block is the opposite: a small number of OPPORTUNITIES, derived from what
the workspace holds at this moment. `fetch_api` reads zero not because nobody
needs an API but because nothing anywhere tells the agent that a credential is
already stored. That is a one-line fix and it is below.

The rule that makes it worth its tokens
---------------------------------------
EVERY LINE MUST BE TRUE OF THIS WORKSPACE AT THIS MOMENT. A block listing a
capability the workspace cannot currently use is worse than no block: it spends
context, and the first time the model acts on a line that turns out to be false
it learns the whole block is furniture too — which is exactly the state the
static tool list is already in, reproduced at higher cost.

Two consequences, both mechanical rather than intended:

  * an offer names the tools that MAKE IT ACTIONABLE in `Offer.tools`, and
    `build()` DROPS any offer naming a tool the receiving agent may not call. A
    subagent whose allow-list refuses `train_model` is never shown a line
    telling it to train a model — that is house rule 6 (a control that will
    refuse must not offer itself) enforced by construction rather than by two
    lists kept in step.

    A tool the prose MENTIONS IN PASSING is not one of those, and it goes in
    `Offer.extra`/`extra_tools` instead. That split is not tidiness: the first
    cut kept one list, so `_credentials` — the module's headline fact, a stored
    key nothing else in the prompt reveals — named `design_pipeline` in a
    subordinate clause, `design_pipeline` is refused to every subagent, and the
    WHOLE credential line was therefore deleted for all three of them while the
    header above it kept asserting that a capability not named here is one this
    workspace cannot use. `_models` lost the fitted artefact the same way. One
    incidental mention must cost that clause, never the fact.
  * a fact that could not be READ is reported as unread, never as zero. "No
    credentials are stored" and "the vault could not be opened" are different
    facts, and the second one rendered as the first sends the agent off to ask
    the user for a key they already gave. A listing TRUNCATED at its cap is a
    third such state and is reported as unread too, not as "no documents here".

Budget
------
This is context, so it is bounded, and by the SAME object every other consumer
budgets with (`context_engine.ContextBudget`) rather than a second scheme:
`default_budget()` is a twentieth of what the window has for content. Offers
carry a rank, the render is ordered by it, and the TAIL is what drops — so the
things a fresh turn cannot discover for itself (a stored credential, a saved
model, whether the rows are ordered) outlive the things it can (a draft
pipeline, one more document). A drop is stated, with a count; it is never
silent, for the same reason `handoff` renders NOT IN THIS HANDOFF every time —
INCLUDING the total drop, where the HEADER goes with the offers rather than
standing alone over nothing and claiming this workspace can do nothing.

What this deliberately does NOT say
-----------------------------------
The file listing. `agent_loop` already puts `workspace_tree` in the prompt and
the handoff carries the files a run wrote, so re-listing datasets here would be
a third copy of one fact. This block only carries what reading those files
CONCLUDES — that the rows have a clock in them, that one of them is a PDF, that
a model trained off one of them can be applied again.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional

# Module level, not inside the function that needs it. `extract` imports
# nothing but the standard library at the top (pdfminer, Pillow and openpyxl
# are all deferred into the readers), so this costs nothing at import time --
# and a lazy import here would have let the two lists below be written without
# ever looking at the module that owns them, which is how they came to
# disagree in the first place.
from app.engines import extract as _extract

logger = logging.getLogger("labrynn.affordances")

HEADER = (
    "WHAT THIS WORKSPACE OFFERS RIGHT NOW — derived from its own contents this turn, "
    "not a tool list. Every line is true of it now; a capability not named here is one "
    "this workspace cannot currently use."
)

#: Header for the facts that could not be read. Separate from the offers on
#: purpose: an offer is something you can do, an unread fact is something
#: nobody knows. Rendering the second as the absence of the first is the defect
#: house rule 5 names, and it is the one that makes a block untrustworthy.
UNREAD_HEADER = "COULD NOT BE READ THIS TURN (unknown, NOT none):"


@dataclass(frozen=True)
class Offer:
    """One thing this workspace can do, and the tools that do it."""

    text: str
    #: Every tool named in `text`, and the ones this offer is FOR. `build()`
    #: refuses to render an offer whose tools the receiving agent cannot call,
    #: so this is not documentation — it is the check. An offer that names a
    #: tool in prose and not here would slip past it, which `test_affordances`
    #: asserts against the real tool enum.
    tools: tuple[str, ...]
    #: Lower survives longer under budget pressure. Ranked by what a fresh turn
    #: could NOT find out for itself: a stored credential is invisible from the
    #: file tree, a draft pipeline is one `design_pipeline show` away.
    rank: int = 5
    #: A trailing clause naming tools OUTSIDE `tools` — the ones this offer
    #: mentions in passing rather than depends on. Rendered only to a receiver
    #: that holds `extra_tools`; dropped, on its own, otherwise. Without this
    #: split one incidental mention deleted the whole fact (see the module
    #: docstring: the credential line reached no subagent at all).
    extra: str = ""
    extra_tools: tuple[str, ...] = ()

    def render(self, allowed: set[str]) -> str:
        """`text`, plus `extra` where the receiver can act on it."""
        if self.extra and allowed.issuperset(self.extra_tools):
            return self.text + self.extra
        return self.text


#: What a failed read returns. NOT None, and not an empty list: `get_project`
#: legitimately returns None for "there is no stored profile", and `names()`
#: legitimately returns [] for "there are no credentials". Both of those are
#: answers; a vault that would not open is not, and collapsing the three into
#: one falsy value is exactly how "not measured" comes to render as zero.
UNREAD = object()


@dataclass
class _Reading:
    """Facts read from the store, with the ones that could not be read named."""

    offers: list[Offer] = field(default_factory=list)
    unread: list[str] = field(default_factory=list)

    def read(self, what: str, fn: Callable[[], Any], recover: str) -> Any:
        """Call `fn`, or record that `what` is UNKNOWN and how to find out.

        Returns `UNREAD` on failure, which no caller may treat as an empty
        result — that is why the failure is recorded here rather than left to a
        caller's `except: pass`. `recover` is the action that would settle it: a
        line saying something is unknown and not what to do about it is house
        rule 6 in miniature.
        """
        try:
            return fn()
        except Exception:
            logger.debug("affordances could not read %s", what, exc_info=True)
            self.unread.append(f"  • {what} — {recover}")
            return UNREAD


def default_budget(llm: Any = None) -> int:
    """Tokens one affordance block may occupy.

    A twentieth of what the window has for content, from the same
    `ContextBudget` every other consumer uses — never a constant, because a
    constant is wrong for every model whose window is not the one it was picked
    for. `llm` is what makes that true rather than merely stated: `detect()`
    reads the window off the MODEL OBJECT, and called without one it falls to
    `DEFAULT_WINDOW_TOKENS` and returns the same 1275 on a 200k-window model as
    on a 32k one. Both callers have the model in hand and pass it.

    The floor exists so the block cannot be squeezed below its first offer,
    which is the one carrying acquisition on an empty workspace.
    """
    try:
        from app.engines.context_engine import ContextBudget

        return max(150, ContextBudget.detect(llm).available // 20)
    except Exception:  # pragma: no cover - defensive, matches handoff's fallback
        logger.debug("window detection unavailable; using a conservative block budget")
        return 300


# ----------------------------------------------------------------------
# The readings
# ----------------------------------------------------------------------
#: The four acquisition doors, keyed by the CONDITION that picks one rather than
#: by what each returns — the measured defect was three overlapping one-line
#: summaries with nothing saying WHICH applies, behind which 5,141 lines of
#: working code ran zero times in 183 steps.
#:
#: The condition sentences are the parent's own, from `agent_loop.SYSTEM_RULES`.
#: Two hand-written copies of "which door is this" is one fact enumerated twice,
#: so `test_affordances.test_the_acquisition_doors_match_the_parents_own_words`
#: asserts every one of these is still literally in the loop's TOOLS block. That
#: test is the join; it fails the moment either side is reworded.
ACQUISITION_DOORS: tuple[tuple[str, str, str], ...] = (
    ("fetch_source(url)", "you know the exact URL of a FILE",
     "It downloads it, checks it parses into rows, and attaches it with its citation."),
    ("open_page(url)", "you know the PUBLISHER, NOT THE FILE",
     "It reads the page's own HTML table and shows you the rows that are on it."),
    # THE FORMAT LIST IS DERIVED, NOT TYPED. It was "a PDF, a scan, a DOCX or
    # an XLSX", which had been wrong by four suffixes since `read_document`
    # learned to open plain text -- the fourth hand-written copy of a list
    # `extract` owns, two hundred lines above the comment on
    # `_TEXT_DOC_SUFFIXES` that records the last time a copy of it caused a
    # real bug. Exact extensions also beat prose categories for the reader:
    # matching ".rst" against the file tree is a lookup, "a scan" is a guess.
    # KNOWN AND LEFT: `_acquisition` now steps aside whenever the workspace
    # holds anything `read_document` can open, so at RENDER TIME "the material
    # is already here" is false -- this door is the one that does not apply.
    # It stays for two reasons: the condition is the PARENT's own sentence,
    # joined by `test_the_acquisition_doors_match_the_parents_own_words`, and
    # this clause is the only thing keeping `read_document` fully specified on
    # a workspace that is still filling up. Dropping it would trade a
    # forward-looking sentence for a real capability. Named in BUILD_AFFORD §10.
    ("read_document(path)", "the material is already here",
     "It is not rows: " + " ".join(_extract.SUPPORTED_SUFFIXES)
     + " — a scan arrives with its OCR confidence."),
    ("fetch_api(url)", "GET one https URL supplied by the user or a recorded search",
     "It stores the bytes with their provenance; it does not parse them."),
)


def _acquisition(
    r: _Reading, datasets: Any, dataset_path: Optional[str], listing: Any
) -> None:
    """Nothing HERE to work with means acquisition is the ONLY move.

    It says so loudest, and it now says it only where it is true: the check
    below is "is there anything here?", not "are there rows?".

    `datasets is UNREAD` is not the same as `datasets == []`: the first is a
    workspace whose index could not be read, and announcing that it has no data
    would send the agent to download a file already sitting in it.

    `listing` is consulted for the same reason one level down: `resources.index`
    scans the top-level `data/` directory only, while `write_file`, `run_python`
    and `transform_data` write wherever the model names them to. A run started
    with no dataset whose agent has just written `results.csv` was being sent to
    download the rows it had in its hand, because the index reported [] and
    nothing else was asked.

    A DOCUMENT IS MATERIAL TOO, and that is the second half of the same check.
    MEASURED on a 133-document corpus: this offer rendered, alone, and its
    first words were "THERE IS NO DATASET HERE. Nothing can be measured ... so
    ACQUISITION is the only move". The model read that, called no reader, and
    finished with "no supported method to extract and ground that number" --
    a faithful reading of a block that had described its workspace as empty.
    Two sentences here are answers to two different questions: "are there
    rows?" (there were not) and "is there anything here?" (there were 133
    files the harness can read). The offer computed the first and asserted the
    second.

    So the same early return covers both, keyed on `extract`'s own
    `SUPPORTED_SUFFIXES` -- the set that answers "can this harness read it at
    all". NOT `TEXT_SUFFIXES`, which would leave this block still claiming a
    PDF-only workspace is empty, and not `EXTRACTED_SUFFIXES`, which is the
    set that misses plain text and is how the defect arrived.

    AND THE BLOCK IS NOT LEFT SILENT. `_text_documents` keys on
    `TEXT_SUFFIXES` and `_documents` on `EXTRACTED_SUFFIXES`, which partition
    `SUPPORTED_SUFFIXES` exactly -- so for every file that newly makes this
    offer step aside, one of those two names it. (The older `DATA_SUFFIXES`
    half of the check has no such guarantee from them; `_ordering` is what
    speaks there, and that was already the case before this line moved.)

    WHAT IT COSTS, stated rather than discovered later: in a workspace holding
    a document and no rows, `fetch_source`, `open_page`, `fetch_api` and
    `web_search` are no longer named by any offer, so `reachable_tools`
    compresses their specifications to one line each. They remain callable --
    the enum is untouched by compression -- and the trade is deliberate: a
    full specification for downloading rows, in front of an agent sitting on
    the material, is what this measurement is about.
    """
    if datasets is UNREAD or datasets or dataset_path:
        return
    if listing is not UNREAD and listing:
        from app.engines.resources import DATA_SUFFIXES

        # ponytail: a `.md` the RUN ITSELF wrote counts as material here,
        # exactly as a `results.csv` it wrote already did. `build()` is handed
        # a listing, not the run's steps, so the distinction
        # `agent_loop._invented_formula` makes -- it excludes paths the run
        # opened or wrote -- is not available in this module. Pass the written
        # paths in if a run is ever measured silencing this offer with its own
        # worklog.
        material = DATA_SUFFIXES + _extract.SUPPORTED_SUFFIXES
        if any(
            str(f.get("path") or "").lower().endswith(material)
            for f in (listing.get("files") or [])
        ):
            return
    doors = "\n".join(
        f"      {call:<20}{condition} — {what}"
        for call, condition, what in ACQUISITION_DOORS
    )
    r.offers.append(Offer(
        text=(
            "  • THERE IS NO DATASET HERE. Nothing can be measured, profiled, tested or "
            "modelled until data arrives, so ACQUISITION is the only move that changes "
            "that, and it is four different doors:\n" + doors + "\n"
            "    If you do not know which, web_search(query) first. Asking the user for a "
            "file is also a complete answer; guessing a URL is not."
        ),
        tools=("fetch_source", "open_page", "read_document", "fetch_api", "web_search"),
        rank=0,
    ))


def _credentials(r: _Reading, project_id: str) -> None:
    """Stored keys, which are invisible from everywhere else in the prompt.

    This is the whole reason `fetch_api` has been called zero times: the key is
    in the vault, and nothing the model can see says so.
    """
    from app.engines import credentials

    names = r.read(
        "whether this workspace holds credentials",
        lambda: credentials.names(project_id),
        "the vault would not open; ask the user rather than assuming there is no key",
    )
    if names is UNREAD or not names:
        return
    r.offers.append(Offer(
        text=(
            "  • CREDENTIALS ARE ALREADY STORED HERE: " + ", ".join(names) + ". The "
            "platforms behind those names are reachable from this workspace without "
            "asking the user for anything. fetch_api(url) GETs one https endpoint and "
            "stores the response with its provenance."
        ),
        # `design_pipeline` is a passing mention, NOT what this offer is for:
        # putting it in `tools` deleted this whole line for every subagent,
        # which is the one fact the module docstring calls its reason to exist.
        tools=("fetch_api",),
        extra=(
            " An endpoint that needs the key IN ITS REQUEST belongs in a design_pipeline "
            "source node, where the credential is a ${NAME} reference the run resolves and "
            "you never see the value."
        ),
        extra_tools=("design_pipeline",),
        rank=1,
    ))


def _models(r: _Reading, models: Any) -> None:
    """Saved models, split by whether they can actually be APPLIED.

    `scoreable` is the exact predicate for "there is a fitted artefact to run",
    and it is False on real rows that carry a real score — so a model row is not
    evidence that anything can be scored, and this block must not say it is.
    """
    if models is UNREAD or not models:
        return
    usable, cited_only = [], []
    for m in models:
        detail = getattr(m, "detail", {}) or {}
        metric = detail.get("metricName") or "score"
        value = detail.get("metricScore")
        # "not recorded" rather than 0: a model whose score never came back and
        # one that scored zero are different facts.
        shown = f"{metric} {value}" if value is not None else f"{metric} not recorded"
        line = f"{m.ref} ({detail.get('algorithm') or 'model'}, target {detail.get('targetColumn') or '?'}, {shown})"
        (usable if detail.get("scoreable") else cited_only).append(line)
    if usable:
        r.offers.append(Offer(
            text=(
                "  • MODELS THIS WORKSPACE ALREADY TRAINED, with a fitted artefact, so they "
                "can be APPLIED to new rows rather than retrained: " + "; ".join(usable)
                + ". Calling train_model again on the same target starts from nothing and "
                "throws this away."
            ),
            # Same split as `_credentials`, same reason: an `adversary` sent to
            # refute a model finding holds `train_model` and not
            # `design_pipeline`, and naming both here told it nothing about the
            # fitted artefact sitting in the workspace — so it retrained from
            # nothing or reported "could not verify", and a grader that cannot
            # refute clears things.
            tools=("train_model",),
            extra=(
                " A model is reused through design_pipeline — add_node(kind='model', "
                "capability='model_score') and reference it by id; the run resolves the id "
                "to its artefact."
            ),
            extra_tools=("design_pipeline",),
            rank=1,
        ))
    if cited_only:
        r.offers.append(Offer(
            text=(
                "  • CROSS-VALIDATED BUT NOT APPLICABLE: " + "; ".join(cited_only)
                + ". These have a measured score and NO fitted artefact, so the score can be "
                "cited and the model cannot be run on new rows. Re-run train_model if you "
                "need one that can."
            ),
            tools=("train_model",),
            rank=4,
        ))


def _ordering(r: _Reading, project_id: str, has_data: bool) -> None:
    """Whether these rows have a clock in them — which opens the temporal tools.

    Read from the STORED profile, never by re-profiling: this block is assembled
    on every turn and a file read per turn is a cost the block cannot justify.
    The absence of a stored profile is therefore a real and common state, and it
    is reported as unread rather than as "no time dimension" — those two send
    the agent to opposite conclusions.
    """
    if not has_data:
        return
    from app import store
    from app.engines.context_engine import order_columns

    profile = r.read(
        "whether these rows are ordered in time",
        lambda: (store.get_project(project_id) or {}).get("datasetProfile"),
        "the stored profile would not read, so treat the ordering as unknown rather than "
        "as absent; profiling the file settles it",
    )
    if profile is UNREAD:
        return
    if not profile:
        # Read successfully, and empty. Distinct from the unread case above, and
        # said out loud because "we looked and there is no profile" is the fact
        # that makes profile_dataset the next move.
        r.offers.append(Offer(
            text=(
                "  • NO DATASET PROFILE HAS BEEN STORED, so nothing here knows this file's "
                "schema, its nulls or whether its rows are ordered in time. "
                "profile_dataset(path) is what finds out, and it STORES what it finds, so "
                "the answer reaches every later turn of this run rather than this line "
                "reappearing."
            ),
            # This used to end "and the temporal tools stay unavailable until it
            # has". Both halves were false: `test_precedence` reads the CSV
            # itself and checks only that the columns are real — there is no
            # profile gate — and the remedy could not have cleared the line
            # anyway, because the loop's `profile_dataset` branch wrote the
            # ledger and never the store. The store write is now there; this
            # says what profiling is actually FOR.
            tools=("profile_dataset",),
            extra=(
                " The temporal tools are not gated on it: test_precedence(path, feature, "
                "target, order_by) reads the file itself. What is missing is the NAME of "
                "the ordering column, which is what profiling hands you."
            ),
            extra_tools=("test_precedence",),
            rank=2,
        ))
        return
    cols = r.read(
        "whether these rows are ordered in time",
        lambda: order_columns(profile),
        "the stored profile could not be read for an ordering column",
    )
    if cols is UNREAD or not cols:
        return
    # `basis` says HOW the column was found to be an axis — "declared by the
    # profiler" reads the whole file, "parsed from the values" reads a sample.
    # Carried rather than flattened, because they are different strengths of
    # claim and only one of them was measured over every row.
    named = ", ".join(f"{c.name} ({c.basis})" for c in cols[:3])
    r.offers.append(Offer(
        text=(
            f"  • THESE ROWS ARE ORDERED IN TIME by {named}. That makes the temporal "
            "questions answerable here and they are not answerable on unordered rows: "
            "test_precedence(path, feature, target, order_by) decides whether a feature "
            "PREDICTS the target or merely REFLECTS it — a correlation cannot tell those "
            "two apart, and REFLECTS is a complete finding that kills a forecasting use. "
            "test_hypothesis also switches to its temporal form on these rows."
        ),
        tools=("test_precedence", "test_hypothesis"),
        rank=1,
    ))


#: Plain-text documents: a README, a codebook, a data dictionary, a methodology
#: note, a manual, a paper somebody wrote in markdown. The document that says
#: what a column MEANS is, far more often than not, one of these.
#:
#: DERIVED, NOT RESTATED, and the history is the argument. This was a literal
#: tuple typed out here, and it was the THIRD copy in the project of "what the
#: harness can read" -- so `_documents` offered `read_document` for the files on
#: `extract.SUPPORTED_SUFFIXES`, this offered `read_file` for the files on its
#: own list, and `read_document` REFUSED every file on this one. The comment
#: that sat here was already right about that; the code was not. An offer
#: naming a tool that cannot open the file it names is worse than no offer, and
#: the fix is not a fourth list but ONE module owning the question: `extract`
#: holds the dispatch, so `extract` says what can be read.
#:
#: The two lists still mean different things and are still two offers. This one
#: is about documentation sitting beside the data; `_documents` is about
#: material that had to be EXTRACTED and therefore carries an OCR confidence.
#: Both now route to the same reader, which is why `_documents` keys on
#: `EXTRACTED_SUFFIXES` and not on the union -- a `.md` must be named once.
_TEXT_DOC_SUFFIXES: tuple[str, ...] = _extract.TEXT_SUFFIXES


def _text_documents(r: _Reading, project_id: str, listing: Any, has_data: bool,
                    objective: str = "") -> None:
    """Plain-text documentation sitting beside the data, unnamed until now.

    MEASURED, DABstep 1273. The workspace held `manual.md`, which states in one
    line: `fee = fixed_amount + rate * transaction_value / 10000`. Nothing in
    the prompt mentioned that the file existed. The agent read the DATA four
    times, never opened the manual, INVENTED a fee formula
    (`fixed_amount + rate/100 * 10`, wrong by a factor of 100), and reported
    4.91715 against a true 0.120132 -- as a completed run, with confidence.

    The harness had certified that number, because `derive` replays and a
    replayed derivation is grounded. Replaying arithmetic you invented proves
    you can repeat it, not that the formula was right. The cheapest defence is
    not a new verdict: it is telling the agent the definition is RIGHT THERE.

    WHY IT IS A SEPARATE OFFER rather than more suffixes on `_documents`: that
    one is built around `read_document`, whose whole subject is extraction and
    OCR confidence, and which REFUSES a `.md` file. An offer naming a tool that
    cannot open the file it names is worse than no offer.

    `has_data` NO LONGER GATES IT, and the reason it used to has moved rather
    than been discarded. The gate's argument was that with no dataset the
    acquisition block is already shouting and two blocks competing for the
    first move is how the real one gets skimmed. That is still true, so
    `_acquisition` now steps aside when the workspace holds readable material
    -- one fact ("is there anything here?") decided in one place, instead of
    two offers each guessing at the other's turn. Only one of the two speaks
    on a documents-and-no-rows workspace, and it is now the one that is true.

    MEASURED, the 133-document corpus: with the gate in place this offer did
    not render, `_documents` keys on `EXTRACTED_SUFFIXES` and had nothing to
    say either, and the block the model received was BYTE-IDENTICAL to the
    block for a completely empty workspace. A block silent about 133 documents
    is not the safe side of being wrong about them.

    `has_data` is still read, for the LEAD: "what the data means may be
    written here" is a line about a data dictionary, and in a workspace with
    no rows it describes nothing. Same offer, same files, the sentence that is
    true of the workspace in front of it.

    A PAPER IN PLAIN TEXT IS A PAPER — the reproduction half
    ----------------------------------------------------------
    MEASURED, FIELD PART IV task 3, and it renames the fault. `reproduce` has
    recorded ZERO invocations in two consecutive field cycles, the second of
    them with a document in the workspace and an objective naming reproduction
    explicitly, and the diagnosis on the record was "reachable but not found".
    It was not. The only offer that names `reproduce` is `_documents`, which
    keys on `extract.SUPPORTED_SUFFIXES` — pdf, docx, xlsx, images. The paper
    was `paper.md`. `.md` is in `_TEXT_DOC_SUFFIXES` and in no other list, so
    this offer fired, named no tool at all, and `reproduce` never entered
    `reachable_tools`: its specification was compressed out of the schema the
    model was shown. **Route absent, not found-and-declined**, and no amount of
    prompting reaches a tool nothing established was reachable.

    The clause is `extra`, not `tools`, for the reason in the module docstring:
    `tools` GATES the whole offer, so naming `reproduce` there would delete the
    "what the data means may be written here" line — this module's other, older
    job — for every subagent whose allow-list refuses `reproduce`. One
    incidental capability must cost that clause, never the fact.
    """
    if listing is UNREAD or not listing:
        return
    docs = [
        str(f.get("path") or "")
        for f in (listing.get("files") or [])
        if str(f.get("path") or "").lower().endswith(_TEXT_DOC_SUFFIXES)
    ]
    if not docs:
        return

    # THE TWO TRIGGERS, and neither is a noun in the objective.
    #
    # (1) the objective's GRAMMAR asks for somebody else's numbers to be
    #     checked. Fires on 1 of the 273 recorded objectives on this disk, and
    #     it is the one that asked for a reproduction. See
    #     `_REPRODUCTION_OBJECTIVE` for the measurement that rejected the
    #     five-noun version of this rule.
    # (2) one of these documents REPORTS A LABELLED FIGURE -- a number sitting
    #     under a Table or Figure caption. This is the trigger that needs no
    #     objective at all, and it is why the routing is not hostage to a
    #     phrasing: a workspace holding a results table holds something to
    #     check. MEASURED over 423 markdown documents here: 4 qualify.
    #
    # Both are FAIL-OPEN and neither removes anything. `objective` defaults to
    # "" so trigger (1) is simply inert until the caller passes one.
    asked = objective_asks_for_reproduction(objective)
    reading = ""
    reports_figures = False
    try:
        from app.engines import workspace_tools as _wt

        root = _wt.project_root(project_id)
        # Bounded by the same 5 the offer text displays: the parse is cached on
        # a digest of the bytes, but the OPEN is not, and a workspace with two
        # hundred notes must not pay for all of them on every prompt build.
        for doc in docs[:5]:
            labelled, text = _candidates_for(root / doc)
            if labelled:
                reports_figures, reading = True, text
                break
    except Exception:  # pragma: no cover - unreadable workspace
        reports_figures, reading = False, ""

    # THE SENTENCE THAT WAS HERE WAS TRUE WHEN IT WAS WRITTEN AND IS NOW FALSE.
    # It read: "read_document(path) opens one and is the only read that can be
    # CITED: a figure quoted from read_file is not evidence and the gate
    # refuses it." Commit `3977a8a` promotes a `read_file` of anything in
    # `extract.TEXT_SUFFIXES` to EXTERNAL_SOURCE, provenance `reported`. The
    # gate does not refuse it. A harness that lies about its own rule steers
    # runs into exactly the abstention this round was opened by.
    #
    # DELETED RATHER THAN CORRECTED, and that is the point of the round. The
    # 140 characters existed to make the model pick the right door; telling it
    # so failed on the very next field run, which is the eighth time advice
    # has failed here. `3977a8a` fixed it in the harness by pricing both doors
    # the same -- so there is no longer a door to pick, and a sentence about
    # how to pick it is furniture whichever way it is worded. What remains is
    # the NAME, which is not advice: `reachable_tools` scans this block for
    # tool names, so this clause is what makes `read_document` specified at
    # all in a workspace whose only documents are plain text.
    route = " read_document(path) opens one."

    reproduction = ""
    if asked or reports_figures:
        reproduction = (
            " ONE OF THESE STATES RESULTS SOMEBODY ELSE COMPUTED"
            + (" (a figure under a Table/Figure caption)" if reports_figures else "")
            + ", and comparing your numbers to theirs in prose is not a check — "
            "reproduce(claims=...) is. Register each figure the document states, with "
            "the document's own method for it and the tolerance its precision allows, "
            "BEFORE computing anything; then submit what the method produced and the "
            "harness decides each verdict. The point of registering first is that the "
            "tolerance cannot then be widened to fit the answer." + reading
        )

    r.offers.append(Offer(
        # SHORT ON PURPOSE. This line costs preamble budget on EVERY turn of
        # every run in a workspace with a readme, and the long version pushed
        # the preamble past its ceiling. The full argument is not lost -- it is
        # in `_invented_formula`, which refuses a finish that rests on a
        # self-written formula while these sit unread, and which MEASURABLY
        # changes behaviour where this line alone did not. Naming the files is
        # all this has to do; the gate does the persuading, once, to the runs
        # that actually need it.
        text=(
            "  • " + ("WHAT THE DATA MEANS MAY BE WRITTEN HERE: " if has_data
                      else "THE MATERIAL HERE IS DOCUMENTS, NOT ROWS: ")
            + ", ".join(docs[:5])
            + (f" (+{len(docs) - 5} more)" if len(docs) > 5 else "")
            + (". A unit, a formula, or a rule that counts blanks as 'applies to "
               "all' is defined there and nowhere in the rows." if has_data
               else ". There are no rows to measure, so what this workspace can "
                    "establish is what these STATE.")
        ),
        # NO `read_file` IN `tools`, deliberately -- the same rule the
        # `_documents` offer follows for `delegate`. `Offer.tools` is the GATE:
        # `build()` drops an offer whose tools the receiving agent cannot call,
        # so it is the list of tools this offer makes REACHABLE. `read_file` is
        # in `_ALWAYS_REACHABLE` and is never gated by anything, and naming it
        # here makes two modules answer "can this workspace do X" -- the
        # second-opinion pattern `reachable_tools` exists to avoid, and which
        # `test_reachability_and_the_affordance_module_do_not_decide_the_same_
        # tool_twice` fails on mechanically.
        #
        # An empty tuple is right, not a gap: nothing has to become reachable
        # for this line to be actionable. The offer is about WHICH FILES exist,
        # not about what may be called.
        tools=(),
        # THE ROUTE. `extra` is rendered only to a receiver that can call
        # every tool in `extra_tools`, and dropped ON ITS OWN otherwise -- so a
        # subagent without them still gets the documentation line above.
        # `reachable_tools` scans this block for tool names, which is what
        # turns the clause into a reachable capability rather than a sentence
        # about one; `read_document` is NOT in `_ALWAYS_REACHABLE`, so without
        # this it is not offered at all in a workspace whose only documents are
        # plain text.
        #
        # WHY THE READER IS NAMED HERE AND NOT IN `text`. `Offer.tools` is the
        # GATE: `build()` drops the whole offer when the receiver lacks one of
        # them, and that would delete "what the data means may be written here"
        # -- this module's older and unrelated job -- for a receiver that
        # cannot read documents. One incidental capability must cost the
        # clause, never the fact. The module docstring records that exact bug
        # happening to the credential line.
        extra=route + reproduction,
        extra_tools=(("read_document",) + (("reproduce",) if reproduction else ())),
        # RANK 1. Second only to "there is no data at all", because reading it
        # is cheap, it happens once, and every measurement taken before it may
        # be measuring the wrong thing.
        rank=1,
    ))



#: One extraction per distinct document text, not one per turn. See the comment
#: at the call site: the work is 210 ms on a real paper and the offer is rebuilt
#: every step, so without this the prompt costs more than the model does.
_CANDIDATE_CACHE: dict[str, tuple[bool, str]] = {}

#: A figure sitting under a TABLE or FIGURE caption. The discriminator between
#: "this document contains numbers" and "this document REPORTS results", and it
#: had to be measured rather than assumed: `candidate_report` returns figures
#: for 4 of 4 README files on this disk, so "has numbers" routes every project
#: with a readme into the reproduction protocol -- the cry-wolf shape that gets
#: a guard deleted. MEASURED over 423 markdown documents in this repository:
#: 4 carry a labelled figure, and three of those are this project's own
#: ledgers. `Section N` is deliberately NOT one of these: prose documents
#: number their sections and papers caption their results.
_RESULT_LABEL = ("table", "figure", "fig", "tab")


def _candidates_for(path: "pathlib.Path") -> tuple[bool, str]:
    """The harness's own reading of a document: `(reports a labelled figure,
    offer text)`. `(False, "")` on anything unexpected -- this is a nicety on a
    prompt, and a document that cannot be read is already reported by the tools
    that read it.

    ONE cache and one extraction for both readers. The flag and the text are
    two views of the same parse; computing them separately would be two answers
    to "what does this document say", which is the defect pattern this codebase
    keeps paying for."""
    try:
        import hashlib

        raw = path.read_bytes()
        key = hashlib.sha256(raw).hexdigest()
        hit = _CANDIDATE_CACHE.get(key)
        if hit is not None:
            return hit
        from app.engines import reproduce as _reproduce

        body = raw.decode("utf-8", "replace")
        report = _reproduce.candidate_report(body)
        labelled = any(
            str(getattr(v, "source", "") or "").strip().lower().startswith(_RESULT_LABEL)
            for v in _reproduce.reported_values(body)
        )
        out = (labelled, (chr(10) + report) if report else "")
        # Bounded: a workspace with many documents must not grow this without
        # limit. 32 distinct texts is far past any real project's paper count.
        if len(_CANDIDATE_CACHE) > 32:
            _CANDIDATE_CACHE.clear()
        _CANDIDATE_CACHE[key] = out
        return out
    except Exception:  # pragma: no cover - unreadable or undecodable
        return (False, "")


#: DOES THE OBJECTIVE ASK FOR A REPRODUCTION? Dispatch on the question's
#: GRAMMAR, which an earlier audit ruled admissible, and NOT on its nouns,
#: which it ruled contamination. The mechanical test is the noun swap: replace
#: every domain word with one from an unrelated field and the pattern must
#: still fire, because nothing it matches is a domain word --
#: `test_reproduction_routing.py` asserts exactly that on two vocabularies.
#:
#: THE USER'S LITERAL TOKEN LIST WAS MEASURED AND IS WRONG ON THREE OF FIVE.
#: Over the 273 recorded objectives on this disk, `\btable\b` fires 6 times and
#: 5 of the 6 are ordinary analysis -- "profile the attached table", "our
#: customer table", "build me the regional rate table". The stem `reproduc`
#: fires on "so the work is reproducible and auditable", which is a request for
#: a log. `paper` and `figure` fire once each, on the same run. Routing on the
#: bare nouns is a guard that cries wolf, and the vocabulary gate's own charter
#: says a guard that cries wolf is deleted by the next person it annoys.
#:
#: What separates them is grammar, in two shapes:
#:   1. the VERB of reproduction, in its verb forms only -- which is why
#:      `reproducible` (an adjective about the work) does not match while
#:      `reproduce` / `reproduction` do;
#:   2. a PARTICIPIAL modifier marking a number as somebody else's -- "the
#:      reported figures", "its published estimates", "the stated results".
#: MEASURED: together they fire on 1 of 273 objectives, and it is the one that
#: asked for a reproduction.
#:
#: FAIL-OPEN. A match ADDS `reproduce` to what this workspace offers. Nothing
#: is removed on a miss, so a user whose phrasing is outside this pattern keeps
#: every capability they had -- which is the property
#: `_objective_asks_for_relationship_map` was flagged SUSPECT for lacking.
_REPRODUCTION_OBJECTIVE = re.compile(
    r"\b(?:"
    r"reproduc(?:e|es|ed|ing|tion)"
    r"|replicat(?:e|es|ed|ing|ion)"
    r"|recomput(?:e|es|ed|ing)"
    r"|re-?creat(?:e|es|ed|ing)"
    r"|(?:reported|published|stated|claimed|quoted|printed)\s+(?:\w+\s+){0,2}?"
    r"(?:figure|value|number|result|statistic|estimate|table|coefficient)s?"
    r")\b",
    re.IGNORECASE,
)


def objective_asks_for_reproduction(objective: str) -> bool:
    """Does this objective ask for somebody else's numbers to be checked?"""
    return bool(_REPRODUCTION_OBJECTIVE.search(objective or ""))


def _documents(r: _Reading, project_id: str, listing: Any) -> None:
    """PDFs, scans and spreadsheets sitting in the workspace, unread.

    The suffixes come from `extract.EXTRACTED_SUFFIXES` — the module that
    actually decides what `read_document` can open — so this cannot come to
    offer a file type the tool refuses.

    THE EXTRACTED HALF, not `SUPPORTED_SUFFIXES`. `read_document` now also
    opens plain text, and `_text_documents` already names those with a
    different and better line: this offer's whole subject is material whose
    text had to be RECOVERED, so it talks about OCR confidence, about how big
    the extracted text turned out to be, and about a table written out as a
    CSV — none of which is true of a README. Keying on the union would name
    every `.md` twice, once under a heading that does not describe it.
    """
    import pathlib

    from app.engines.extract import EXTRACTED_SUFFIXES

    if listing is UNREAD or not listing:
        return
    docs = [
        str(f.get("path") or "")
        for f in (listing.get("files") or [])
        if str(f.get("path") or "").lower().endswith(EXTRACTED_SUFFIXES)
    ]
    if not docs:
        if listing.get("truncated"):
            # THE THIRD STATE. `list_files` caps at MAX_LIST_ENTRIES, newest
            # first, so on a busy workspace the oldest file is outside the
            # slice — and the commonest document of all, a data dictionary
            # uploaded before any work started, is exactly the oldest file.
            # Returning silently here renders "nobody looked at the older
            # files" as "there are no documents here", under a header saying
            # read_document is a capability this workspace cannot use: house
            # rule 5 broken inside the module written to enforce it.
            r.unread.append(
                "  • whether this workspace holds documents — the listing was capped at "
                f"{len(listing.get('files') or [])} of {listing.get('count') or 'many'} "
                "files, newest first, and a data dictionary is usually the OLDEST file "
                "here; search_files(pattern) finds it by name"
            )
        return
    # HOW BIG IS WHAT WAS ALREADY EXTRACTED. Measured off disk, not guessed
    # from the PDF: `read_document` writes the full text beside the source, so
    # once it has run there is a real number here, and before it has run there
    # is nothing to warn about and no warning given.
    long_text = ""
    candidates = ""
    try:
        from app.engines import workspace_tools as _wt

        root = _wt.project_root(project_id)
        biggest = 0
        biggest_path = None
        for doc in docs:
            stem = "".join(
                ch if ch.isalnum() or ch in "-_" else "-"
                for ch in pathlib.Path(doc).stem)[:60]
            candidate = root / f"{stem}-text.txt"
            if candidate.is_file():
                size = candidate.stat().st_size
                if size > biggest:
                    biggest, biggest_path = size, candidate
        # Three observation windows. Below that, reading it back costs a step or
        # two and nothing here is worth saying.
        if biggest > 3 * 6_000:
            long_text = (
                f" ONE OF THEM IS ALREADY EXTRACTED AND IS {biggest:,} CHARACTERS — "
                f"about {1 + biggest // 6_000} read_file steps to go through, and it "
                "does NOT stay in your context: the prompt keeps the last 8 turns, so "
                "text you read at step 1 is gone by step 10 and re-reading it costs the "
                "same steps again. Measured on a 6-page paper: four full re-reads, "
                "seven of thirty steps, and the run ended having measured nothing. "
                "WRITE DOWN what you need from it — the claimed figures, the method — "
                "the first time you read it, so the second look is cheap."
            )
            # WHAT THE HARNESS ALREADY READ, put in front of the model instead
            # of asked for from memory. `reproduce` was called ZERO times in 61
            # runs while being reachable -- the blocker was its precondition,
            # which is writing out every figure unaided before computing.
            #
            # CACHED, and the cache is the whole reason this is affordable.
            # `candidate_report` is 210 ms on a paper-sized document, measured,
            # against a 5 ms per-step budget for harness work -- and this block
            # runs on EVERY prompt build. The report is a property of the
            # DOCUMENT, not of the turn, so it is computed once per distinct
            # text. Keyed on a digest of the bytes rather than (mtime, size):
            # that pair collides for same-length writes inside one clock tick,
            # which `run_graph` already found and deleted for the same reason.
            if biggest_path is not None:
                candidates = _candidates_for(biggest_path)[1]
    except Exception:  # pragma: no cover - unreadable workspace
        long_text = ""
        candidates = ""

    r.offers.append(Offer(
        text=(
            "  • DOCUMENTS HERE THAT ARE NOT ROWS: " + ", ".join(docs[:5])
            + (f" (+{len(docs) - 5} more)" if len(docs) > 5 else "")
            + ". reproduce(claims=...) is how a PAPER gets checked: register the "
            "figures it states, with the paper's own method for each and the "
            "tolerance its precision allows, BEFORE computing anything — then "
            "submit what the method produced and the harness decides each verdict. "
            "read_document(path) reads them and reports, per page, whether the text "
            "came from a text layer or from OCR and how confident that was — so a number "
            "lifted out of a scan arrives with the chance it is an OCR error attached to "
            "it. A data dictionary is usually one of these, and it is what says what a "
            "column MEANS, which no statistic can tell you." + long_text + candidates
        ),
        # `reproduce` is named here and NOWHERE ELSE, which is what keeps it
        # out of the preamble of every run that has no paper in it: a tool is
        # reachable when this block names it (see `reachable_tools`), so the
        # reproduction protocol costs prompt budget exactly in the workspaces
        # that hold a document to reproduce.
        tools=("read_document", "reproduce"),
        # NO `delegate` CLAUSE HERE, deliberately. `delegate` is in
        # `_ALWAYS_REACHABLE`, so its full specification and the subagent
        # catalogue -- which already says `literature` returns "CHECKED CLAIMS
        # rather than pages" -- are in the prompt on every turn of every run.
        # An affordance repeating an always-specified tool is a line that is
        # never news, and `test_prompt_compression` asserts exactly that against
        # the unconditional set. What is NOT in any tool specification, and
        # cannot be, is how big THIS workspace's document turned out to be; that
        # is the part above.
        rank=2,
    ))


def _knowledge(r: _Reading, project_id: str) -> None:
    """Checked external claims — and the withheld ones, which are NOT usable.

    `for_context` is the only admissible route for an external claim into a
    prompt; `withheld` is its counterpart. Both are reported, and the withheld
    ones are reported as WITHHELD rather than as a count of available knowledge,
    because a contradicted claim presented as knowledge is the precise failure
    the knowledge layer exists to prevent.
    """
    from app.engines import knowledge

    usable = r.read(
        "the checked knowledge in this workspace",
        lambda: knowledge.for_context(project_id),
        "the knowledge base would not read; do not assume it is empty",
    )
    held = r.read(
        "the withheld knowledge claims in this workspace",
        lambda: knowledge.withheld(project_id),
        "the knowledge base would not read; withheld claims may exist",
    )
    # UNREAD on both halves means the block says nothing about knowledge and the
    # unread lines carry it instead. One half readable is still worth reporting.
    if usable is UNREAD and held is UNREAD:
        return
    if not usable and not held:
        return
    parts = []
    if usable is UNREAD:
        parts.append(
            "the admissible claims could not be read, so how much checked knowledge is "
            "available here is UNKNOWN — not none"
        )
    elif usable:
        corroborated = sum(1 for c in usable if int(c.get("independentSources") or 0) > 1)
        parts.append(
            f"{len(usable)} claim(s) are admissible ({corroborated} carried by more than one "
            "independent source); knowledge_context recalls them with their source counts"
        )
    else:
        parts.append("no claim is admissible yet; knowledge_context would return nothing")
    if held is UNREAD:
        parts.append("whether any claim is WITHHELD could not be read")
    elif held:
        parts.append(
            f"{len(held)} further claim(s) are WITHHELD as unchecked, contradicted or stale. "
            "They are not knowledge and knowledge_context will not return them — do not "
            "treat them as available and do not cite them"
        )
    r.offers.append(Offer(
        text="  • EXTERNAL KNOWLEDGE RECORDED HERE: " + "; ".join(parts)
             + ". None of it measures anything about these rows: it is a lead to go and test.",
        tools=("knowledge_context",),
        rank=2,
    ))


def _signals(r: _Reading, project_id: str) -> None:
    """Declared signal slugs. Without one, `publish_signal` can only refuse."""
    from app.engines import signals

    rows = r.read(
        "the signals this workspace has declared",
        lambda: signals.list_signals(project_id),
        "the signal store would not read; do not invent a slug on the strength of it",
    )
    if rows is UNREAD or not rows:
        return
    slugs = [str(s.get("slug") or "") for s in rows if s.get("slug")]
    if not slugs:
        return
    r.offers.append(Offer(
        text=(
            "  • SIGNALS THIS WORKSPACE HAS DECLARED: " + ", ".join(slugs[:6])
            + ". publish_signal(slug, value_key, path) publishes a figure from a file you "
            "produced as the NEXT VERSION of one of these, which is what makes a number "
            "re-checkable later instead of a line in a report. It refuses any slug not in "
            "that list, so these are the only ones that exist."
        ),
        tools=("publish_signal",),
        rank=3,
    ))


def _draft(r: _Reading, project_id: str) -> None:
    """A half-built pipeline the user and a previous turn were assembling."""
    from app.engines import pipeline_design

    graph = r.read(
        "the pipeline draft in this workspace",
        lambda: pipeline_design.load_draft(project_id),
        "the draft would not load; reading it back directly is the way to find out",
    )
    if graph is UNREAD:
        return
    nodes = list(getattr(graph, "nodes", None) or [])
    if not nodes:
        return
    r.offers.append(Offer(
        text=(
            f"  • A PIPELINE DRAFT IS IN PROGRESS with {len(nodes)} node(s). "
            "design_pipeline(action='show') reads it back; it is unfinished until it is "
            "promoted, and it is the only artefact of this run that can be re-run next "
            "month against a different file."
        ),
        tools=("design_pipeline",),
        rank=4,
    ))


def _saved_pipelines(r: _Reading, project_id: str) -> None:
    from app import store

    pipelines = r.read(
        "saved runnable pipelines",
        lambda: store.list_pipelines(project_id),
        "the saved pipeline list could not be read; do not assume a schedule can run",
    )
    if pipelines is UNREAD:
        return
    runnable = [
        pipeline for pipeline in pipelines
        if pipeline.get("version", 0) > 0 and pipeline.get("stepCount", 0) > 0
    ]
    if not runnable:
        return
    entries = "; ".join(
        f"{pipeline['pipelineId']} ({pipeline['name']})" for pipeline in runnable[:5]
    )
    r.offers.append(Offer(
        text=(
            "  • SAVED PIPELINES IN THIS WORKSPACE: " + entries
            + ". If the user asks for unattended refresh, design_pipeline(action='schedule') "
            "can put one on the existing clock. Name a slug and pass args pairs for "
            "pipeline_id, interval_sec, output_step and output_key from a measured run. "
            "Scheduling an unfinished draft is not possible."
        ),
        tools=("design_pipeline",),
        rank=4,
    ))


# ----------------------------------------------------------------------
# The block
# ----------------------------------------------------------------------
def build(
    project_id: str,
    *,
    tools: Iterable[str],
    dataset_path: Optional[str] = None,
    budget_tokens: Optional[int] = None,
    llm: Any = None,
    objective: str = "",
) -> str:
    """The affordance block for an agent holding exactly `tools`.

    `tools` is the RECEIVING agent's own tool set — the parent's `ACTION_SCHEMA`
    enum, or a subagent spec's allow-list — and offers naming anything outside
    it are dropped rather than rendered. That is the scoping the subagents need:
    a subagent told to `train_model` by a block whose allow-list then refuses
    `train_model` is a control that offers itself and then says no.

    Returns "" when there is nothing true to say. An empty string is correct and
    is the common case on a workspace that holds one CSV and nothing else — a
    block that pads itself out to look substantial is the failure mode this
    module was written to end.

    `objective` is the run's own question, and it is the ONE input here that is
    not a fact about the workspace. It is read for its GRAMMAR only (see
    `_REPRODUCTION_OBJECTIVE`), it can only ADD an offer, and it defaults to ""
    so a caller that does not pass it gets exactly the previous behaviour.
    """
    allowed = set(tools)
    r = _Reading()

    from app.engines import resources
    from app.engines import workspace_tools as wt

    # Read ONCE and passed to both readers that need it. `_acquisition` needs it
    # because the resource index only sees `data/`, `_documents` because that is
    # where the PDFs are; two calls would be two chances for the two to disagree
    # about the same workspace within one block.
    listing = r.read(
        "what files this workspace holds",
        lambda: wt.list_files(project_id),
        "the workspace would not list; the file listing above is the last known state",
    )

    index = r.read(
        "what this workspace has produced",
        # produced_only=False: an UPLOADED csv is still a dataset, and treating
        # it as absent would put the acquisition block in front of an agent
        # sitting on the user's own file.
        lambda: resources.index(project_id=project_id, produced_only=False),
        "the resource index would not read; the workspace tree above is still authoritative",
    )
    datasets = models = UNREAD
    if index is not UNREAD:
        datasets = [x for x in index if x.kind == resources.KIND_DATASET]
        models = [x for x in index if x.kind == resources.KIND_MODEL]

    _acquisition(r, datasets, dataset_path, listing)
    _credentials(r, project_id)
    _models(r, models)
    _ordering(r, project_id, bool((datasets is not UNREAD and datasets) or dataset_path))
    _text_documents(
        r, project_id, listing,
        has_data=bool((datasets is not UNREAD and datasets) or dataset_path),
        objective=objective,
    )
    _documents(r, project_id, listing)
    _knowledge(r, project_id)
    _signals(r, project_id)
    _draft(r, project_id)
    _saved_pipelines(r, project_id)

    # THE SCOPING CHECK. Not a review step someone has to remember: an offer is
    # rendered only if every tool it names is callable by the agent receiving it.
    offers = [o for o in r.offers if allowed.issuperset(o.tools)]
    offers.sort(key=lambda o: o.rank)
    if not offers and not r.unread:
        return ""

    from app.engines.context_engine import estimate_tokens

    ceiling = default_budget(llm) if budget_tokens is None else max(120, int(budget_tokens))
    head = [HEADER]
    tail = ([UNREAD_HEADER] + r.unread) if r.unread else []
    rendered = [o.render(allowed) for o in offers]

    # Drop from the TAIL, one offer at a time, and say how many went. The unread
    # block is never dropped: it is the shortest thing here and the only part
    # whose absence would be read as a fact about the workspace.
    kept = list(rendered)
    while kept:
        dropped = len(rendered) - len(kept)
        note = (
            # No tool named in the note: the note is rendered to whoever asked,
            # and a name here escapes the scoping filter above (house rule 6).
            [f"  ({dropped} further offer(s) omitted for context budget — the least "
             "urgent ones; their absence is a budget fact, not a fact about this "
             "workspace)"]
            if dropped else []
        )
        text = "\n".join(head + kept + note + tail)
        if estimate_tokens(text) <= ceiling:
            return text
        kept.pop()
    # Everything dropped. The HEADER goes with them: over zero offers it asserts
    # that a capability not named here is one this workspace cannot use, which
    # on an empty workspace means "this run can do nothing" on the exact turn
    # where acquisition was the only move and the budget was the only problem.
    # A drop is stated with a count, and the total drop is the one that most
    # needs saying.
    return "\n".join(
        [f"  ({len(rendered)} workspace affordance(s) omitted entirely for context "
         "budget — this says NOTHING about what this workspace can do; ask it "
         "directly rather than concluding anything from this line)"] + tail
    )
