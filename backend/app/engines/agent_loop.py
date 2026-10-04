"""The agentic loop — the model chooses the next action.

What this changes
-----------------
Labrynn's LangGraph pipeline is a fixed six-node sequence: profile, hypothesise,
plan, execute, observe, next-actions. It is deterministic, auditable, and the
model chooses nothing in it. That determinism is the moat for *verification*,
but it is also a ceiling: the harness can only ever ask the questions its
templates can express.

This module adds the other half — the Claude Code shape. The model sees the
objective, the workspace, and a tool list; it picks a tool; the harness runs it
for real and hands back the real result; the model picks again. It can read a
file it wrote, run a script, see the traceback, fix the line, and re-run.

The division of labour, and why it is not a contradiction
---------------------------------------------------------
    The model proposes.  The harness disposes.

The model gets full latitude over WHAT to investigate and WHAT code to write.
It gets none over what is true:

  * every observation it sees is the real output of real execution — the loop
    never summarises, paraphrases or invents a tool result;
  * code runs in ExecutionSandbox under real RAM and wall-clock limits;
  * file access is confined to the project workspace by path resolution;
  * the final answer is checked by AntiHallucinationEngine against a ledger of
    what was actually observed, and unsupported claims are reported as such.

So a smarter model makes Labrynn better at asking; it cannot make Labrynn
looser about answering. That is the moat surviving contact with autonomy.

No LLM configured
-----------------
There is no model to make choices, so there is no loop. `run()` returns
`stopped_reason="no_model"` immediately and the caller falls back to the
deterministic graph, which needs no model at all. This module NEVER fabricates
a plan to look busy.

`no_model` means EXACTLY that, and nothing else. It used to also cover a budget
refusal, an open circuit breaker and a schema failure — four facts that need
four different user actions, reported as one, so a user whose second run was
refused by the budget was told to go and configure a provider they already had.
See STOP_REASONS and `classify_stop`.
"""
from __future__ import annotations

import json
import logging
import math
import os
import pathlib
import csv
from pathlib import Path
import re
import threading
import time
import uuid
from concurrent import futures
from contextlib import contextmanager
from dataclasses import dataclass, field
from collections.abc import Mapping
from typing import Any, Callable, Collection, Iterable, Optional

from app.engines import recovery as _recovery
from app.engines import replay as _replay
from app.engines import step_budget as _budget
from app.engines.graph_recorder import GraphRecorder
from app.engines.antihallucination import (
    AntiHallucinationEngine, ClaimKind, Evidence, EvidenceKind, text_carries,
)
# `ran=False is not passed=True`, already typed once. A second three-field
# named tuple meaning the same thing is the drift this codebase keeps paying for.
from app.engines.flow_inspector import Check as _Check
from app.engines import flow_inspector as _fi
from app.engines.capabilities import (
    CapabilityError,
    CapabilityRegistry,
    register_builtins,
)
from app.engines.llm import (
    LEDGER, Budget, LabrynnLLM, PromptPlan, Section, estimate_tokens,
)
from app.engines.llm.schema import mapping_schema, pairs_to_mapping
from app.engines import recall as _recall
from app.engines import workspace_state
from app.engines.context_usage import (
    CAT_AFFORDANCES, CAT_HANDOFF, CAT_HISTORY, CAT_INSTRUCTION, CAT_OBJECTIVE,
    CAT_PLAN, CAT_RECALL, CAT_STATE, CAT_SYSTEM, CAT_TOOLS,
    ContextUsage, over_budget_categories, run_spend,
)
from app.engines import affordances as _affordances
from app.engines import consent
from app.engines import distill
from app.engines import objective as _objective
from app.engines import prompt_compiler
from app.engines import provenance
from app.engines import reproduce as _reproduce
from app.engines import run_graph as _run_graph
from app.engines import selfcontradiction as _selfcontradiction
from app.engines import statname as _statname
from app.engines import subagent as _subagent
from app.engines import model_session as _model_session
from app.engines.handoff import build as build_handoff
from app.engines.run_state import RunState
from app.engines import workspace_tools as wt

logger = logging.getLogger("labrynn.agent_loop")

# A step is one model decision plus its execution. The cap is a runaway guard;
# the loop normally ends because the model called finish().
MAX_STEPS = 24
MAX_OBSERVATION_CHARS = 6_000

# Tools whose handlers already cap their own observation before `delivered()`
# sees it. For these tools, an observation landing exactly on the cap is not
# proof that it fit; it is the one length at which hidden truncation is most
# likely. `read_file` is deliberately absent because the workspace reader
# returns whole chunks and carries its own explicit truncation fields.
_SELF_CAPPING_TOOLS = frozenset({
    "run_python",
    "read_document",
    "read_page",
    "inspect_rows",
    "profile_dataset",
    "transform_data",
    "test_hypothesis",
    "rank_signals",
    "screen_leakage",
})

#: The share of the HISTORY budget one observation may occupy.
#:
#: A sixth, so six full-size observations still fit beside each other in the
#: history budget. A quarter was tried and leaves only four, which is thin for a
#: run that reads several documents.
_OBSERVATION_HISTORY_SHARE = 1 / 6

#: AND AN ABSOLUTE CEILING, which the share alone does not give.
#:
#: A pure share of the window grows without limit: on a 1,000,000-token model it
#: reaches 330,000 characters, ~82,000 tokens for ONE tool result. That is
#: unbounded growth wearing the costume of adaptivity, and it is charged at the
#: rate of whatever model is configured -- fine at $0.03/M, real money on a
#: frontier model, and the harness is meant to be indifferent to which is
#: plugged in.
#:
#: 40,000 characters is about 10,000 tokens: larger than almost any single
#: document a run reads in one go (`manual.md` is 22,127), and small enough that
#: no single observation can dominate a prompt. Past this, paging is the correct
#: behaviour rather than a limitation.
_OBSERVATION_CEILING_CHARS = 40_000

#: Name words that SUGGEST a file has been superseded, for the triage note's
#: hint. FIVE, and the list does not grow: `last season` and `last_campaign`
#: were fitted to a measured task and are gone, and nothing was added in their
#: place. A vocabulary with one entry per benchmark is not a recogniser, it is a
#: record of what has been seen — and the hint it feeds never quarantines
#: anything on its own, so a word this set does not hold costs a reading, not an
#: answer.
_SUPERSEDED_NAME_WORDS = frozenset({"old", "stale", "backup", "archive", "prior"})


def _workspace_triage_note(project_id: str, objective: str) -> str:
    """Deterministic workspace reading before the model chooses tools.

    This is intentionally not a benchmark shortcut. A real user says "I uploaded
    messy files" and expects Labrynn to look around before guessing a target.
    The loop already lets the model call `list_files`, `read_document` and
    `profile_dataset`; this note makes the same product invariant explicit:
    notes/instructions, stale copies and likely tabular candidates are visible
    before the first model decision.
    """
    try:
        root = wt.resolve_in_project(project_id, ".")
    except Exception:
        return ""
    rows: list[dict[str, Any]] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = str(path.relative_to(root))
        if rel.startswith(".") or "/." in rel:
            continue
        lower = rel.lower()
        kind = "other"
        if lower.endswith((".txt", ".md", ".rst")):
            kind = "note"
        elif lower.endswith((".csv", ".tsv", ".xlsx", ".xls", ".json", ".jsonl")):
            kind = "table"
        # A NAME IS A HINT, NEVER A VERDICT, and this codebase already says so
        # about exactly this situation: `screen_leakage` reports "the NAME
        # 'run_id' pattern-matches an id/score/outcome column. This is a hint
        # only; it never quarantines on its own and must be confirmed against
        # the data." That is the right epistemics for a filename too, and it is
        # borrowed rather than reinvented.
        #
        # IT WAS A SUBSTRING MATCH AND THE SUBSTRING WAS `old`. On a real
        # workspace `household.csv`, `threshold.csv`, `goldfield.csv` and
        # anything under a directory called `folder/` were every one of them
        # announced to the model as STALE/DISTRACTOR, in a note that tells it to
        # pick "the main non-stale table" — a false flag on a user's only good
        # file is a silent wrong answer, which is the worst outcome this product
        # has. Matching the name's own WORDS means a word has to BE the word.
        #
        # AND TWO OF THE TOKENS WERE FITTED TO A MEASURED TASK. `last season`
        # could never match anything (it carries a space, and a filename splits
        # on non-alphanumerics) and `last_campaign` is a phrase from a benchmark
        # no fixture in this repository exercises. Both deleted: a vocabulary
        # that grows one entry per task we happened to measure is the defect,
        # not the guard. Nothing was added in their place.
        words = set(re.split(r"[^a-z0-9]+", lower))
        hinted = bool(words & _SUPERSEDED_NAME_WORDS)
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        rows.append({"rel": rel, "kind": kind, "hinted": hinted, "size": size,
                     "path": path})
    if not rows:
        return ""

    note_lines = [
        "WORKSPACE TRIAGE — deterministic pre-read before choosing a tool.",
        "Do not infer the objective from a date/id column. First use user notes to identify the actual question, then choose the table that answers it.",
        "A `name hint` below reads the FILENAME ONLY and is not evidence: a file whose name carries `old` or `archive` may still be the only current one, and a superseded file may be named anything at all. What settles it is a note that names the file, or the data. If a note says a file should not be used, treat it as a distractor unless the user explicitly asks for history.",
        "Files:",
    ]
    for row in rows[:24]:
        mark = " (name hint: may be superseded; confirm)" if row["hinted"] else ""
        note_lines.append(f"  - {row['rel']} [{row['kind']}, {row['size']} bytes]{mark}")

    for row in [r for r in rows if r["kind"] == "note"][:4]:
        try:
            text = row["path"].read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        text = re.sub(r"\s+", " ", text).strip()
        if text:
            note_lines.append(f"Note excerpt from {row['rel']}: {text[:700]}")

    for row in [r for r in rows if r["kind"] == "table"][:8]:
        suffix = row["path"].suffix.lower()
        if suffix not in (".csv", ".tsv"):
            continue
        try:
            with row["path"].open("r", encoding="utf-8", errors="replace", newline="") as fh:
                sample = fh.read(4096)
            dialect = csv.excel_tab if suffix == ".tsv" else csv.excel
            parsed = list(csv.reader(sample.splitlines(), dialect=dialect))
            header = parsed[0] if parsed else []
            nrows = max(0, len(parsed) - 1)
        except Exception:
            continue
        if header:
            note_lines.append(
                f"Table header from {row['rel']}: {', '.join(header[:16])}"
                + (f" (sample rows read: {nrows})" if nrows else "")
            )
    return "\n".join(note_lines)


def observation_cap(window_tokens: int = 0) -> int:
    """How many characters of one observation the model is handed.

    A FIXED 6,000 was the same mistake `_HISTORY_KEEP` was: one number for every
    model, when windows differ by more than thirty times. It is ~1,500 tokens --
    4.7% of a 32k window and 0.15% of a 1M one -- so a large model was being fed
    through a straw.

    THE COST IS STEPS, NOT TOKENS. `manual.md` is 22,127 characters, which at
    6,000 is FOUR reads: four model decisions, four chances to lose the thread,
    and on gpt-oss-20b four chances to hit the emission failure that ends runs.
    Measured today, the same document arrives in ONE read at a cap derived from
    a 131k window -- and a run that spends three fewer steps is a run with three
    fewer opportunities to fail.

    THE SAVING IS IN STEPS, AND A STEP IS EXPENSIVE. Every step re-sends the
    whole prompt, so four reads of one document cost four full prompts --
    36,000 to 75,000 input tokens on a typical run -- to deliver content that is
    identical either way. The document is paid once; the steps are paid in full.
    A bigger cap is CHEAPER here, not more generous.

    Bounded at both ends. The floor is the old constant, so no model is worse
    off than before and nothing changes where the window is unknown; the ceiling
    stops a large-window model being handed an 82,000-token observation it is
    billed for at whatever rate happens to be configured.
    """
    if window_tokens <= 0:
        return MAX_OBSERVATION_CHARS
    budget_tokens = window_tokens * _HISTORY_WINDOW_SHARE * _OBSERVATION_HISTORY_SHARE
    # `estimate_tokens` is chars/4, so the inverse is chars = tokens * 4.
    scaled = int(budget_tokens * 4)
    return max(MAX_OBSERVATION_CHARS, min(scaled, _OBSERVATION_CEILING_CHARS))


def _repaired_path(project_id: str, raw: str) -> tuple[str, bool, Optional[int]]:
    """Recover the real file from a path argument with prose stuck to it.

    MEASURED, four runs. A model that cannot express `offset` as a separate
    field writes it into `path` instead:

        "data/manual.md?offset"
        "data/manual.md satisfy offset requirement if needed or offset
         parameter specified in docs"
        "data/manual.md Landed offset 5000 correctly if given path is clean,
         wait let me pass clean path and offset 5000 integer properly"

    Every one of those names a real file in its first token and then keeps
    talking. The schema offers `offset` correctly, the catalogue says so, and
    the cut marker now prints the exact JSON to copy — and it still happens,
    because this is a weak model failing at encoding rather than at intent.

    Refusing costs a step and teaches nothing; the run then burns its budget on
    FileNotFoundError and gets cut for circling. So the harness reads what was
    plainly meant, takes an offset out of the debris if one is there, and SAYS
    it did both. Liberal in what it accepts, explicit about the repair.

    Returns (path, was_repaired, offset_found_or_None). A path that resolves as
    given is returned untouched, which is every well-formed call.
    """
    from app.engines import workspace_tools as wt

    raw = (raw or "").strip()
    try:
        if wt.resolve_in_project(project_id, raw).is_file():
            return raw, False, None
    except Exception:
        pass
    # The longest leading run of the string that names something real. Longest
    # rather than first token, so "my data/two words.csv" is still reachable.
    best = ""
    for cut in range(len(raw), 0, -1):
        head = raw[:cut].strip().strip("?,;:'\"")
        if not head or len(head) < len(best):
            break
        try:
            # A FILE, never a directory. `data/nope.md` truncates to `data/`,
            # which exists — so an honest "that file is not there" would become
            # a read of a folder, and a typo would look like a successful
            # repair. A missing file must still be missing.
            if wt.resolve_in_project(project_id, head).is_file():
                best = head
                break
        except Exception:
            continue
    if not best:
        return raw, False, None
    found = None
    m = re.search(r"offset\D{0,12}?(\d+)", raw[len(best):])
    if m:
        try:
            found = int(m.group(1))
        except ValueError:
            found = None
    return best, True, found


#: DEFINED IN `recovery`, RE-EXPORTED HERE. It was defined here, and the loop's
#: refusal guard — `recovery.fingerprint`, its third and most important caller —
#: could not reach it, because `recovery` is imported BY this module and cannot
#: import it back. So the guard kept its own weaker predicate, dropping only
#: `thought`/`tool`, and an identical call with one extra `{"unused": null}`
#: earned a fresh fingerprint and was executed again. The import direction chose
#: which copy was wrong; defining it at the end of the arrow removes the choice.
#: See `recovery.meaningful_args`, which carries the original docstring.
meaningful_args = _recovery.meaningful_args


_PY_DYNAMIC_FILE_READ = re.compile(
    r"\b(open|read_text|read_bytes|run_path)\s*\(|\bPath\s*\([^)]*\)\s*\.\s*read_"
)


def _run_python_reads_files_dynamically(action: Mapping[str, Any]) -> bool:
    """Whether a Python snippet names file reads the run graph cannot preprice."""
    code = str((action or {}).get("code") or "")
    return bool(code and _PY_DYNAMIC_FILE_READ.search(code))


def _tool_from_args(action: dict, dataset_path: str = "") -> str:
    """The tool an action's ARGUMENTS name, when exactly one fits. Else "".

    MEASURED, DABstep task 5. The model emitted

        {thought: "Aggregate transaction counts by issuing_country",
         path: "data/payments.csv", ops: [...], output_path: "..."}

    -- a complete, correct `transform_data` call with the `tool` key missing.
    The harness refused it, listed fifteen tool names, and the step was gone.
    The action was not ambiguous: `ops` is declared by ONE branch of the wire
    schema and by no other, and the harness had that schema in hand.

    That is the defect class this codebase keeps finding in itself -- the fact
    was available and was discarded before the consumer saw it.

    DERIVED FROM THE WIRE SCHEMA, NOT A HAND-WRITTEN TABLE. The schema is what
    a provider was actually shown, so the two cannot drift; a second list of
    "args that mean transform_data" would be wrong the first time an op gained
    an argument.

    UNIQUE OR NOTHING. A guess between two candidates would run something the
    model did not ask for, which is worse than the refusal it replaces -- and
    the refusal is still there for that case. `thought` is ignored because every
    branch declares it, so it discriminates nothing.
    """
    supplied = set(meaningful_args(action))
    if not supplied:
        return ""
    reachable = reachable_tools(
        ACTION_SCHEMA["properties"]["tool"]["enum"],
        dataset_path=dataset_path, affordance_block="",
    )
    fits = []
    for branch in (compressed_action_schema(reachable).get("anyOf") or []):
        props = branch.get("properties") or {}
        enum = ((props.get("tool") or {}).get("enum") or [])
        if len(enum) != 1:
            continue
        accepted = {k for k in props if k not in ("tool", "thought")}
        required = {k for k in (branch.get("required") or [])
                    if k not in ("tool", "thought")}
        # Every argument given is one this tool takes, AND everything the tool
        # needs is present. The second half is what stops a bare `{path: ...}`
        # matching the first of nine tools that accept a path.
        if supplied <= accepted and required <= supplied:
            fits.append(enum[0])
    return fits[0] if len(fits) == 1 else ""


def _tool_branch(tool: str, dataset_path: str = "") -> Optional[tuple[set, set]]:
    """One tool's (accepted, required) argument names, off the wire schema."""
    reachable = reachable_tools(
        ACTION_SCHEMA["properties"]["tool"]["enum"],
        dataset_path=dataset_path, affordance_block="",
    )
    for branch in (compressed_action_schema(reachable).get("anyOf") or []):
        props = branch.get("properties") or {}
        enum = ((props.get("tool") or {}).get("enum") or [])
        if enum == [tool]:
            return (
                {k for k in props if k not in ("tool", "thought")},
                {k for k in (branch.get("required") or []) if k not in ("tool", "thought")},
            )
    return None


def _tool_named_in_payload(action: Optional[dict], dataset_path: str = "") -> str:
    """The tool the model named in a key that is not `tool`. Else "".

    MEASURED, BLADE `reading` on gpt-oss-20b, identically in 4 of 4 runs. The
    model emitted a harmony envelope addressed `to=read_page` around the body

        {"action": "read_file", "path": "data/codebook.md"}

    and `client._structured` fills a missing `tool` from the envelope, so the
    call ran as `read_page` and was refused: "read_page needs 'url'". It then
    tried the same call again, then put the path in `url` (refused -- not
    https), then invented a raw.githubusercontent URL (404), and the run died
    at its step ceiling having measured nothing. Six steps, zero measurements,
    on a file sitting in the workspace.

    THE MODEL HAD SAID WHICH TOOL IT WANTED. `read_file` is in the tool enum,
    the one argument it supplied is `path`, and `path` is exactly what
    `read_file` requires and `read_page` does not accept. Every fact needed to
    route it correctly was in the payload and was discarded -- the same defect
    `_tool_from_args` was written for, arriving through a different door.

    WHY `action` IS NOT SPECIAL-CASED. Any key may carry it: models put the
    tool name in `name`, `action`, `function` and `kind` depending on which API
    they were trained against. So the VALUE is what is read, against the tool
    enum, and no key list can go stale. `action` genuinely belongs to
    `design_pipeline` and `outliers`, whose values are `show`/`add_node`/... and
    `clip`/`remove`/`flag` -- none of which is a tool name, so a real one is
    never mistaken for a declaration.

    UNIQUE OR NOTHING, and the residue must fit: two names, or a name whose
    tool cannot run on what is left, returns "" and the refusal stands.

    AND THE RESIDUE MUST EXIST. "The residue must fit" is VACUOUS when there is
    no residue: `set() <= accepted` and `required <= set()` are both true for
    any tool that requires nothing, so a one-key payload whose single VALUE
    happened to be a tool name routed to that tool on no evidence at all.
    MEASURED: 32 such routes on a dataset turn, 30 into `query_graph`, whose
    branch there is `(set(), set())` -- and they SUCCEEDED, so nothing objected.

        {"tool": "search_files", "regex": "query_graph"}       -> ran query_graph
        {"tool": "list_files", "pattern": "query_graph"}       -> ran query_graph
        {"tool": "test_precedence", "feature": "train_model"}  -> ran train_model

    Those are not declarations. That is a model GREPPING the workspace for the
    name of a tool it does not understand -- exactly what a compressed turn
    invites -- and the harness answered the search by running the thing searched
    for and spending the step. The measured true case has a real residue
    (`{"action": "read_file", "path": "..."}` leaves `path`, which is what
    `read_file` requires), so demanding one costs it nothing.

    The price is a payload that names a tool and supplies NOTHING ELSE
    (`{"action": "list_files"}`): no longer routed, the refusal stands. Never
    observed, and one unhelped step is cheaper than a wrong step that succeeds.
    """
    args = meaningful_args(action)
    enum = set(ACTION_SCHEMA["properties"]["tool"]["enum"])
    named = {str(v) for k, v in args.items() if k != "tool" and str(v) in enum}
    if len(named) != 1:
        return ""
    candidate = next(iter(named))
    branch = _tool_branch(candidate, dataset_path)
    if branch is None:
        return ""
    accepted, required = branch
    residue = {k for k, v in args.items() if str(v) not in named}
    if not residue:
        return ""
    return candidate if residue <= accepted and required <= residue else ""


def _tool_that_can_run(action: Optional[dict], tool: str, dataset_path: str = "") -> str:
    """`tool`, or a tool the payload names when `tool` CANNOT run as called.

    Only fires when the declared tool CANNOT run as called, so a working call
    is never re-routed. Two ways it cannot: an argument it requires is absent,
    or it is not in the schema this turn at all.

    THE SECOND CASE IS THE MEASURED ONE and the first version of this missed it
    -- `read_page` returns no branch here, so a `branch is None` early return
    handed back the very tool that could not run. "Not offered this turn" is
    the strongest possible evidence a call will not work, not a reason to stop
    looking.
    """
    branch = _tool_branch(tool, dataset_path)
    if branch is not None and branch[1] <= set(meaningful_args(action)):
        return tool
    return _tool_named_in_payload(action, dataset_path) or tool


def _obs(obj: Any) -> str:
    """A tool result as the MODEL receives it -- the one place that decides.

    Observations were serialised with `json.dumps(..., indent=2)` at TWENTY-FOUR
    separate call sites in this file. That is the shape every drift in this
    codebase has taken: a rule enforced by everyone remembering it.

    TOON when it is smaller, the original JSON when it is not, decided per
    observation by comparison rather than by assumption (`encode_if_smaller`).
    MEASURED on `profile_dataset`: 14,777 chars of JSON against 4,420 of TOON,
    which is not only 70% of the tokens but the difference between the model
    seeing 13 of 21 columns and seeing all 21 -- observations are capped at
    MAX_OBSERVATION_CHARS and the JSON did not fit.

    It never returns something larger than the JSON would have been, so no
    observation can be made worse by an object shape nobody anticipated.
    """
    # `json.dumps` HERE, DELIBERATELY, and never `_obs`.
    #
    # This line was written by a regex that rewrote every
    # `json.dumps(x, indent=2, default=str)` in this file into `_obs(x)` -- and
    # the pattern matched this function's OWN body, so `_obs` called itself
    # forever. Every observation in the run became
    # "RecursionError: maximum recursion depth exceeded"; one DABstep task spent
    # 18 of 18 steps on it. A mechanical edit applied to the file that defines
    # the helper will eat the definition, and the fallback is exactly the
    # expression being replaced.
    return compact.encode_if_smaller(
        obj, json_text=json.dumps(obj, indent=2, default=str, ensure_ascii=False))


def delivered(observation: str, tool: str = "", start: int = 0,
              path: str = "", cap: int = 0) -> str:
    """What the MODEL is actually handed for a step — with the cut announced.

    THIS IS THE CUT THAT MATTERS. `step.observation` keeps the tool's full
    output on the run, but the prompt only ever carries
    `observation[:limit]`, so 6,000 characters is the real
    ceiling on what a step can teach the model. It was applied silently.

    THE PRINCIPLE IS ALREADY THIS CODEBASE'S. `workspace_tools.read_file` states
    it for its own 200,000-byte ceiling — "truncated with an explicit marker
    rather than silently cut — a silent truncation makes the agent reason about
    a file it only partly saw and never know it" — and `context_engine` opens
    with the same rule ("Nothing is cut silently ... a truncated observation
    carries an inline `[truncated: ...]` marker"). Both are one layer away from
    the place the prompt is built, and that place obeyed neither.

    MEASURED, DABstep 2697: `read_file` returned a 22,126-character manual in
    full and the model received 6,000 characters of it, ending inside section
    5.1.2, with nothing saying so. Its next four steps read "Read sections 5 to
    10 of manual.md", "Read the rest of manual.md starting from section 5.1.2",
    and a `run_python` whose only job was to print the part the reads would not
    hand over. Five of 25 steps, and the run ended with no answer. Those were
    not re-reads of something it held; they were a correct attempt to reach the
    73% of a document the harness was cutting off identically every time. The
    marker is the half that says so, and `read_file`'s `offset` is the half that
    makes the rest reachable — a marker naming a wall with no door is a taunt.
    """
    body = str(observation or "")
    # `cap` from the caller, which knows this model's window; the constant is
    # only the floor for a caller that does not. See `observation_cap`.
    limit = max(cap or 0, MAX_OBSERVATION_CHARS)

    # THE LIMIT THE PRODUCER APPLIED, NOT THE ONE DELIVERY APPLIES.
    #
    # The 23 `_dispatch` return sites slice to `MAX_OBSERVATION_CHARS`, a
    # module constant. `limit` is derived from the model window. Those were one
    # number until `observation_cap` became window-derived, and this test has
    # compared a fixed slice against a moving cap ever since.
    #
    # MEASURED, FIELD_01 F4: `len(body) == limit` can only hold for a 6,000
    # slice when `limit` is itself 6,000, i.e. on a window under ~27k tokens.
    # At the live default it is 28,835, so the announcement could not fire at
    # all, and five self-capping tools filed observations of exactly 6,000
    # characters with nothing saying they had been cut. A checker reads the
    # number the producer used; deriving a second one and comparing them is the
    # defect class this file keeps paying for.
    if tool in _SELF_CAPPING_TOOLS and len(body) == MAX_OBSERVATION_CHARS:
        # AND IT DOES NOT SAY "THE REST IS STILL THERE". The marker below says
        # exactly that, and it is true of `read_file` -- whose bytes are on
        # disk and addressable by `offset` -- and FALSE here: the handler
        # discarded the remainder before this function was called, so no
        # offset, re-read or continuation returns it. Announcing a recoverable
        # cut that is not recoverable spends the next step on a route that
        # cannot work, which is the failure the marker exists to prevent,
        # arriving from the other side.
        #
        # NOT A SECOND TRUNCATION. The body is already at or under `limit`, so
        # nothing is cut again; the note is trimmed into the cap only in the
        # case where the two limits coincide and there is no room, which is
        # exactly what this function already did at that window.
        # AND THE REMEDY IS THE ONE THIS CALL CAN TAKE, not a fixed pair.
        #
        # MEASURED, FIELD_03 F4: this branch fires correctly and with zero
        # false positives -- 21 firings in 169 self-capping observations on the
        # pinned snapshot, and 21 of 21 are a tool whose ONLY argument is
        # `path` (37 of 37 recorded calls). Both remedies it used to print
        # need an argument that tool has not got, so the note was true about
        # the cut and impossible about the fix, and a run following it spends a
        # step learning that. The motivating story named a tool that has never
        # come near this cap.
        #
        # DERIVED FROM `_dispatch`, NOT FROM A TOOL LIST. `_arguments_each_tool
        # _reads` already parses which arguments each branch actually reads and
        # `_wrong_tools_argument` already depends on it, so the remedy moves
        # when the dispatch moves. A hand-written table beside it is the second
        # answer this file has been bitten by three times.
        _its_args = _arguments_each_tool_reads().get(tool) or frozenset()
        # `limit`/`columns` bound what comes BACK; `output_path` sends the whole
        # of it somewhere addressable; `code` means the work is a program the
        # model wrote, so the program can write the file itself. Those are this
        # harness's own schema names, and every one of them is checked for
        # rather than assumed.
        _remedies = []
        _narrow = sorted(_its_args & {"limit", "columns"})
        if _narrow:
            _remedies.append(
                "ask for less with " + " or ".join(f"`{a}`" for a in _narrow))
        if "output_path" in _its_args:
            _remedies.append("send the whole of it to a file with `output_path` "
                             "and read that file back in pieces")
        if "code" in _its_args:
            _remedies.append("have the code write its full output to a file and "
                             "read that file back in pieces")
        note = (
            "\n\n[CUT: this tool capped its own output at "
            f"{len(body):,} characters. The rest was not returned and no offset "
            "brings it back. "
            + ("; or ".join(_remedies).capitalize() + "."
               if _remedies else
               "THIS CALL HAS NO REMEDY: it takes no argument that narrows what "
               "it returns and none that sends its output anywhere but here, so "
               "it surveys the whole of what it was pointed at or nothing. Ask "
               "for the part you need from a tool that returns a SELECTION.")
            + "]"
        )
        if len(body) + len(note) <= limit:
            return body + note
        return body[:max(0, limit - len(note))] + note

    if len(body) <= limit:
        return body

    # WHOSE NUMBER IS THE DENOMINATOR — the whole of F5b, decided here.
    #
    # MEASURED, FIELD_03 F5b, re-derived on a 140,579-character document at
    # cap 28,835: before the fetch change this marker read "28,607 of 140,579
    # characters"; after it, "28,608 of 28,877". The delivered bytes were
    # identical; the denominator was not. `len(body)` is the size of what this
    # function was HANDED, and once `read_file` fetches one page that is the
    # page, not the file -- so the model was told it held 99.1% of a document
    # it held 20.3% of. This is the incident in this function's own docstring,
    # recreated from the opposite side: there the model knew bytes were missing
    # and chased them; here it would not chase them, because the harness said
    # there were none.
    #
    # NEITHER PRODUCER OWNS A CHARACTER TOTAL. The reader's own marker says
    # "<max_bytes> bytes of <st_size>" -- a character count labelled bytes
    # against a byte count from stat() -- and it is destroyed on every
    # truncated read anyway, because it is appended PAST the cap. The file's
    # length in characters is known to nobody without reading the whole file,
    # and the paging guard exists to not pay for that read.
    #
    # So this states only what it owns: how much was shown, where the next one
    # starts, and -- for an observation that is itself a window -- that the
    # total is not in this message. A TOOL THAT TAKES AN `offset` IS A WINDOW;
    # read off `_dispatch` rather than named, so a second paging tool inherits
    # the honest sentence instead of silently regressing to the old one. With
    # the map unavailable the answer to both questions is unknown, and the
    # sentence that claims least is the one that ships.
    _reads = _arguments_each_tool_reads()
    _takes_offset = "offset" in (_reads.get(tool) or ())
    _whole = bool(_reads) and not _takes_offset

    # RESERVED, NOT APPENDED AND HOPED FOR — the pattern the grounding note
    # below already uses, for the same reason: appending past the cap is a
    # no-op. Measured twice so the offset names where the body ACTUALLY stops
    # rather than where it would have stopped without the marker; the second
    # marker can only be shorter, so the cap still holds.
    def marker(shown: int) -> str:
        # NO OFFSET IS NAMED, and that is deliberate.
        #
        # `shown` counts characters in THIS message, which equals a position in
        # the file only for a chunk that started at zero. On any later chunk it
        # names the offset the caller just used, so a run following the advice
        # pages over one window forever — measured as [5828, 5828, 5828] across
        # a 25,800-character file.
        #
        # Computing the true position needs the chunk's start, which lives in
        # `read_file`'s `offset` key and is not in the text this function is
        # handed. Passing it through is a real fix and a larger one; naming a
        # wrong offset meanwhile would be worse than naming none, because a run
        # that trusts it loses steps and concludes the file is repeating.
        #
        # What the cut itself says is the part that matters, and it is true for
        # every chunk: bytes are missing from THIS MESSAGE, not from the file.
        # THE EXACT NEXT OFFSET, computed here, because asking the model to
        # compute it does not work.
        #
        # MEASURED, three separate runs. Told only that `offset=N` exists, a run
        # wrote its arithmetic into the path argument — "data/manual.md Landed
        # offset 5000 correctly if given path is clean, wait let me pass clean
        # path and offset 5000 integer properly in schema object" — and three
        # such failures cut its budget at eight steps. The schema offers
        # `offset` correctly (verified to the wire, `anyOf` intact); what the
        # model cannot reliably do is the addition.
        #
        # `start` is the offset the CALLER asked for, passed in by the loop.
        # Without it `shown` is a position in this window rather than in the
        # file, and every chunk after the first names the offset just used —
        # measured as [5828, 5828, 5828]. Naming a wrong offset and naming none
        # were both tried; this names the right one.
        # THE EXACT ACTION, as JSON, because function-call notation does not
        # survive contact with the model.
        #
        # MEASURED across three runs. Told `read_file(path, offset=5815)`, the
        # model wrote the offset INTO the path — "data/manual.md?offset",
        # "data/manual.md?", "data/manual.md Landed offset 5000 correctly if
        # given path is clean, wait let me pass clean path and offset 5000
        # integer properly in schema object" — and the repeated failures cut its
        # budget. The schema offers `offset` correctly all the way to the wire
        # (verified: `anyOf` intact, 15 branches, the read_file branch carrying
        # it), and the catalogue signature says so too. What the model cannot do
        # is translate a signature into a two-field object.
        #
        # So it is not asked to translate anything. The next action is printed
        # in the form it has to emit, filled in, ready to copy.
        nxt = json.dumps({"tool": tool or "read_file", "path": path or "<this file>",
                          "offset": start + shown})
        rest = (
            f" To continue from exactly where this stops, emit: {nxt}"
            if _takes_offset else
            " Write it to a file and read it back in pieces, or narrow what you "
            "asked for."
        )
        return (
            f"\n\n[CUT: you were shown {shown:,}"
            + (f" of {len(body):,}" if _whole else "")
            + " characters. The rest is still there; it was dropped from this "
            "message only."
            + ("" if _whole else
               " This message is ONE WINDOW onto it and does not say how long "
               "the whole is.")
            + rest + "]"
        )

    shown = max(0, limit - len(marker(limit)))
    return body[:shown] + marker(shown)

#: The default token ceiling for one run. Named rather than written inline in
#: `AgentLoop.__init__` because `StartAgentRunRequest.maxTokens` is its default
#: too: the API and the loop must not be able to disagree about what an
#: unspecified budget is. It used to be a literal in the constructor with no
#: field anywhere that could raise it, so a user whose run died at
#: `budget_exhausted` had no action available to them at all.
#: Formats a script can QUERY, as opposed to prose it can only read. Paging a
#: paper is how you read a paper; paging a 531 KB JSON through the context
#: window is the wrong tool for a file that answers a question in one line of
#: pandas or json.load.
_QUERYABLE_SUFFIXES = (".json", ".jsonl", ".csv", ".tsv", ".parquet")

#: Pages of ONE queryable file before the harness stops paying for the next one.
#:
#: MEASURED, DABstep 1871 -- a task whose historical failure is already recorded
#: in this file's grounding-gate comment. Eight of its ten steps were `read_file`
#: paging fees.json and merchant_data.json. Every read returned real content, so
#: the barren-step guard was right to stay silent and the re-read note was right
#: not to fire: no bytes were repeated and paging past a cut is deliberately not
#: a repeat. Each step was progress by every per-step measure available, and the
#: aggregate was fatal -- 578,243 tokens, and a finish turn that had grown to
#: need 60,197 it no longer had.
#:
#: THREE, because two reads of a structured file is orientation and the fourth
#: is a strategy. DABstep 1464 answered the same family of question by loading
#: the whole file in ONE `run_python` step and got all 416 ids exactly right, so
#: the route this names is not a suggestion -- it is the one that works.
_PAGES_BEFORE_A_SCRIPT = 3

DEFAULT_MAX_TOKENS = 200_000

#: MEASURED on an alpha run of 28 professional tasks against the live backend:
#: 16 model calls bought 5 completed steps — 3.2 calls per step.
#:
#: The ceiling was `max_steps + 4`, which assumes ~1 call per step. It is not
#: one: a structured-output repair, a strategy step-down, a gate refusal and an
#: adjudication bounce each spend a CALL inside the same step. With that
#: constant every one of the 28 runs stopped at `budget_exhausted` after 5-6 of
#: the 10 steps it had been asked for, filed `runStatus=failed`, and threw away
#: measurements it had already made. Deriving the ceiling from the measurement
#: is what makes `max_steps` mean what its name says.
MEASURED_CALLS_PER_STEP = 3.2

#: Consecutive steps that may return NOTHING before the harness stops the
#: pattern. Three, not one: an empty file is a real fact a run may legitimately
#: meet, and killing a step over the first one would refuse honest work. Three
#: in a row is no longer a fact about the data, it is a loop. DABstep 1753 ran
#: ELEVEN and spent 674,443 tokens reaching no answer.
_MAX_BARREN_STEPS = 3

#: Tools with their own repeat reporting, which the repeat guard leaves alone.
#: `read_file` answers "have I seen these bytes" through `_reading_ledger`, as
#: INFORMATION and never a refusal, and that is deliberate with its own tests:
#: paging a long document is how you read a long document. A second answer to
#: one question is the defect this file keeps meeting -- measured here, it
#: suppressed that note outright.
_REPORTS_ITS_OWN_REPEATS = frozenset({"read_file"})

#: Arguments every action may carry, whoever the tool is. `thought` would
#: otherwise be reported as `design_pipeline`'s argument, because that is the one
#: branch that reads it.
_UNIVERSAL_ARGS = frozenset({"thought", "tool"})


def _tolerated(action: dict[str, Any], key: str) -> str:
    """A key the harness ACCEPTS but does not ADVERTISE.

    "Does this branch read it" and "should the model be offered it" had become
    one question: `_arguments_each_tool_reads` parses literal `action.get("...")`
    out of `_dispatch`, so a tolerated MISSPELLING read that way was advertised --
    `search_files` carried `path`'s description, written for read/write/edit_file,
    beside `glob`'s saying it has no `path`. This call says which a read is."""
    return str(action.get(key) or "").strip()


def _arguments_each_tool_reads() -> dict[str, frozenset[str]]:
    """Which argument names each tool actually reads, READ OFF `_dispatch`.

    DERIVED, NOT ENUMERATED. A hand-written table of tool arguments is a second
    answer to a question `_dispatch` already answers, and this file has been
    bitten three times by exactly that: the flow inspector's op vocabulary was
    written in pandas spelling and falsely halted real steps, and a `demo()`
    guard scanned names so the three checks added after it were invisible to it.
    Twenty-eight branches move; a list beside them does not.

    Cached on the module because it parses this file's own source.
    """
    global _TOOL_ARGS
    if _TOOL_ARGS is not None:
        return _TOOL_ARGS

    import ast

    def keys_under(node: Any) -> set[str]:
        found: set[str] = set()
        for n in ast.walk(node):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and n.func.attr == "get" and isinstance(n.func.value, ast.Name)
                    and n.func.value.id == "action" and n.args
                    and isinstance(n.args[0], ast.Constant)
                    and isinstance(n.args[0].value, str)):
                found.add(n.args[0].value)
            if (isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name)
                    and n.value.id == "action" and isinstance(n.slice, ast.Constant)
                    and isinstance(n.slice.value, str)):
                found.add(n.slice.value)
        return found

    # THE FILE, NOT THE LIVE CLASS. `inspect.getsource(AgentLoop._dispatch)`
    # needs `AgentLoop` to exist, and `PROPERTY_OWNERS` -- one of this map's
    # callers -- is built at module exec time, thousands of lines before the
    # class statement runs. Reading the source off disk answers the same
    # question at any moment, including that one.
    try:
        module = ast.parse(pathlib.Path(__file__).read_text(encoding="utf-8"))
    except (OSError, SyntaxError):  # pragma: no cover - source unavailable
        _TOOL_ARGS = {}
        return _TOOL_ARGS
    tree = next((n for n in ast.walk(module)
                 if isinstance(n, ast.FunctionDef) and n.name == "_dispatch"), None)
    if tree is None:  # pragma: no cover - renamed without updating this
        _TOOL_ARGS = {}
        return _TOOL_ARGS

    reads: dict[str, frozenset[str]] = {}
    for stmt in ast.walk(tree):
        if not isinstance(stmt, ast.If):
            continue
        test = stmt.test
        if not (isinstance(test, ast.Compare) and isinstance(test.left, ast.Name)
                and test.left.id == "tool" and len(test.ops) == 1):
            continue
        op, comp = test.ops[0], test.comparators[0]
        names: list[str] = []
        if isinstance(op, ast.Eq) and isinstance(comp, ast.Constant):
            names = [comp.value]
        elif isinstance(op, ast.In) and isinstance(comp, (ast.Tuple, ast.Set, ast.List)):
            names = [e.value for e in comp.elts
                     if isinstance(e, ast.Constant) and isinstance(e.value, str)]
        keys = frozenset(keys_under(stmt)) - _UNIVERSAL_ARGS
        for name in names:
            if isinstance(name, str) and keys:
                reads[name] = keys
    _TOOL_ARGS = reads
    return _TOOL_ARGS


_TOOL_ARGS: Optional[dict[str, frozenset[str]]] = None


def _owners_from_dispatch() -> dict[str, set[str]]:
    """`_arguments_each_tool_reads` turned inside out: argument -> its tools."""
    owners: dict[str, set[str]] = {}
    for tool, args in _arguments_each_tool_reads().items():
        for arg in args:
            owners.setdefault(arg, set()).add(tool)
    return owners


def _wrong_tools_argument(tool: str, action: dict[str, Any]) -> str:
    """A call that names NONE of its tool's arguments and one of another's.

    MEASURED, BLADE `teachingratings`: eleven `list_files` calls, ten of them
    `{"url": ""}`. `_dispatch` reads `pattern`, found nothing, substituted the
    default `**/*`, listed the whole workspace and returned ok=True -- so the
    model was told its call SUCCEEDED, saw the same listing every time, and had
    no way to learn that the argument it wrote was dropped on the floor. The run
    spent sixteen steps and 188,725 tokens and reached one measuring step.

    The repeat guard fired on eight of those calls and refused three, which
    bounded the damage without ever naming the cause: "you already asked this"
    is true and useless when the run does not know its argument is being
    discarded. A guard on the SYMPTOM cannot fix an input the harness silently
    throws away -- the same lesson as every other one here, that an absent check
    is not a passed check.

    TWO CONDITIONS, AND BOTH ARE THE POINT:

      * the tool got NONE of its own arguments. One of its own means the call is
        well formed and any extra key is harmless noise -- and the harness's own
        empty-match advice asks for `{"path": null, "pattern": "**/*"}`, so a
        rule that objected to spare keys would refuse the call it just demanded.
      * at least one key belongs to a DIFFERENT tool. An unrecognised key is a
        typo or a stray, not evidence the model confused two calling
        conventions, and refusing on it would punish noise rather than confusion.

    Absent either, this says nothing: a bare `{}` is a legal call to a tool with
    defaults, and it stays legal.
    """
    reads = _arguments_each_tool_reads()
    mine = reads.get(tool)
    if not mine:
        # `delegate` and `knowledge_context` read the whole action or none of
        # it, so there is no set of "its own arguments" to be missing.
        return ""
    # Presence, not truth: `{"url": ""}` is the measured case, and a key whose
    # value is empty was still the key the model chose to write.
    sent = {k for k, v in action.items() if v is not None and k not in _UNIVERSAL_ARGS}
    if sent & mine:
        return ""
    elsewhere = {k: sorted(t for t, keys in reads.items() if k in keys and t != tool)
                 for k in sorted(sent)}
    elsewhere = {k: owners for k, owners in elsewhere.items() if owners}
    if not elsewhere:
        return ""
    wrong = "; ".join(f"`{k}` is {', '.join(owners[:3])}'s argument"
                      for k, owners in elsewhere.items())
    return (
        f"{tool} does not read " + ", ".join(f"`{k}`" for k in elsewhere) + " -- "
        f"{wrong}. {tool} reads {', '.join(sorted(mine))}, and none of those was "
        f"given, so this call carried no instruction it could act on. It was NOT "
        f"run: running it would have used the default for every argument and "
        f"returned a success that had nothing to do with what was asked. "
        f"Re-emit it with " + " or ".join(f"`{k}`" for k in sorted(mine)) + " set."
    )


def _normalise_action_args(action: dict[str, Any], *, project_id: str = "") -> dict[str, Any]:
    """Repair common schema-near action shapes without changing intent.

    These are not benchmark aliases. They are the places a user/model naturally
    says the right thing in the wrong slot:

    * local file search says `query`, while the deterministic tool says `regex`;
    * running a script names a `path`, while the sandbox takes executable code;
    * file edits from other editors often use `old`/`new`;
    * paper reproduction prose says a paper's `value`, while the protocol's
      contract names the preregistered number `claimed`.

    The repair is deliberately one-way and only fills a missing canonical key,
    so an explicit correct key always wins.
    """
    if not isinstance(action, dict):
        return action
    out = dict(action)
    tool = str(out.get("tool") or "").strip()

    if tool == "search_files" and "regex" not in out and "query" in out:
        out["regex"] = out["query"]

    if tool == "edit_file":
        if "old_string" not in out and "old" in out:
            out["old_string"] = out["old"]
        if "new_string" not in out and "new" in out:
            out["new_string"] = out["new"]

    if tool == "run_python" and "code" not in out and str(out.get("path") or "").strip():
        path = str(out.get("path") or "").strip()
        if path.endswith(".py"):
            try:
                source = wt.resolve_in_project(project_id, path).read_text(encoding="utf-8")
            except Exception:
                source = ""
            out["code"] = source or (
                "from pathlib import Path\n"
                f"exec(Path({path!r}).read_text(encoding='utf-8'))"
            )

    if tool == "reproduce":
        claims = out.get("claims")
        if isinstance(claims, list):
            repaired = []
            changed = False
            for claim in claims:
                if isinstance(claim, dict):
                    claim = dict(claim)
                    if "claimed" not in claim and "value" in claim:
                        claim["claimed"] = claim["value"]
                        changed = True
                repaired.append(claim)
            if changed:
                out["claims"] = repaired

    return out


#: Calls the finish turn needs on top of the steps: the finish action itself,
#: and one revision after a gate refusal. Not a safety margin — a margin is a
#: guess, and a guess is what `+4` was.
FINISH_CALLS = 2

#: MEASURED per-step token cost, on a real workspace at a realistic point in a
#: run (eight turns of history, a stored profile, recall active):
#:
#:     per call ~8,399 tokens (7,999 in + ~400 out)
#:     per step ~26,877 tokens, at 3.2 calls per step
#:
#: About 5,700 of each call is the static preamble -- system rules, tool specs,
#: action schema. That is CACHEABLE and, on the measured provider, not cached
#: (see `capabilities`), so it is paid in full every call.
MEASURED_TOKENS_PER_STEP = 27_000


#: `[[figure 1]]` on a line of its own -- the placement token SYSTEM_RULES used
#: to ask for.
_FIGURE_PLACEMENT_RE = re.compile(r"^[ 	]*\[\[\s*figure\s*\d+\s*\]\][ 	]*$",
                                  re.I | re.M)
_FINAL_RESULT_BLOCK_RE = re.compile(
    r"<<<LABRYNN_RESULT>>>.*?<<<(?:END|END_LABRYNN_RESULT)>>>", re.S
)


#: Lines the HARNESS wrote TO the model, which must never reach the user.
#:
#: Each of these is a bounce: the evidence gate, the adjudicator or the
#: reproduction protocol refusing a finish and telling the model what to change.
#: They are written in the second person and name internal machinery, and the
#: model reads them in the transcript like any other observation — so it can
#: quote one straight back into its revised answer. MEASURED on BLADE
#: `mortgage`: the final answer carried "ADJUDICATION (the harness, not you)"
#: verbatim, which tells a researcher that a gate fired without telling them
#: anything they can act on.
#:
#: The gate's VERDICT still travels with the answer — it is carried structurally,
#: on the finding, where a UI can render it. What is stripped is the instruction
#: to the model, which was never addressed to the reader.
_HARNESS_TO_MODEL = (
    "ADJUDICATION (the harness, not you)",
    "REPRODUCTION (the harness, not you)",
    "FINISH REFUSED by the evidence gate",
    "GROUNDING (the harness, not you)",
)


#: Whitespace, for comparing a line the model wrote against the line the
#: harness wrote. A model re-indents and re-wraps what it quotes; nothing else
#: about the comparison is fuzzy.
_WS_RE = re.compile(r"\s+")

#: How much of a line has to match before it counts as an echo of harness text.
#:
#: The short lines a bounce contains are the ones an ANSWER also contains --
#: "", "---", "Or:", a bare figure -- and keying on those would let the
#: harness's own punctuation delete the model's. 24 characters is longer than
#: every such line in the refusals this file composes and shorter than every
#: sentence in them.
_ECHO_MIN_CHARS = 24


def _harness_echoes(said: Iterable[str]) -> frozenset[str]:
    """Every line the HARNESS itself wrote to the model, normalised for compare.

    THE SOURCE OF TRUTH IS WHAT WAS WRITTEN, NOT A LIST OF WHAT TO LOOK FOR.
    `_HARNESS_TO_MODEL` is a deny-list of four marker strings, and this
    codebase has already paid for that shape once: `api/workflows.py:54`
    records `redact_step` dropping one field by name, so every field added
    after it shipped by default. MEASURED here, statically, at `6930b4b`: of
    the sixteen refusal bodies the finish door composes, **one** carries a
    marker. The other fifteen are strippable only by coincidence, and any
    refusal added next is too.

    So the caller hands in the text the harness actually produced this run and
    an answer line is removed when it IS one of those lines. A refusal written
    tomorrow is covered on the day it is written, with no list to remember.
    """
    out: set[str] = set()
    for text in said:
        for line in str(text or "").splitlines():
            norm = _WS_RE.sub(" ", line).strip().casefold()
            if len(norm) >= _ECHO_MIN_CHARS:
                out.add(norm)
    return frozenset(out)


def _without_harness_feedback(answer: str, said: Iterable[str] = ()) -> str:
    """Take the harness's own bounce messages back out of a final answer.

    TWO PASSES, AND THE ORDER IS THE POINT.

    1. LINE BY LINE against `said` -- what the harness provably wrote this run.
       Exact, so nothing the model composed itself is touched, and complete, so
       a bounce with no marker in it is still removed.
    2. WHOLE PARAGRAPHS against `_HARNESS_TO_MODEL`, unchanged. This is the only
       thing that can clean an answer whose harness text was never recorded --
       a replay, or a caller that passes no `said` -- and the live corpus holds
       exactly one such answer (`run-98a16e08`, 2026-09-20: 1,274 characters
       carrying "ADJUDICATION (the harness, not you)" with its bullet and its
       closing instruction). Pass 1 runs FIRST so that on a real run the
       recorded lines are gone before this blunter pass can take a measured
       result out with them.

    WHY PASS 2 IS NOT ENOUGH ON ITS OWN, measured against the live function at
    `6930b4b`: a bounce headline on its own line INSIDE a content paragraph
    took the whole paragraph, turning a 446-character measured result into
    "Recommend no change." -- 20 characters. Paragraphs were chosen to avoid
    orphaning a bounce's bullets under a deleted headline; pass 1 drops those
    bullets individually, because they are harness lines too.

    AND AN ANSWER THAT WAS NOTHING BUT THE BOUNCE NOW RETURNS EMPTY. It used to
    return the bounce verbatim (`return out or answer`), which fired the strip
    and then undid it -- MEASURED: a single-paragraph answer containing a
    marker came back unchanged, marker included. Empty is the honest value and
    it is not a dead end: the caller asks `_finish_with_no_answer` with THIS
    string on the next line, so a finish that was only an echo is bounced for a
    real answer rather than shipped.
    """
    if not answer:
        return answer
    echoes = _harness_echoes(said)
    lines = answer.splitlines()
    kept_lines = [
        ln for ln in lines
        if _WS_RE.sub(" ", ln).strip().casefold() not in echoes
    ]
    dropped = len(kept_lines) != len(lines)
    if dropped:
        answer = "\n".join(kept_lines)
    if any(m in answer for m in _HARNESS_TO_MODEL):
        dropped = True
        para = chr(10) * 2
        answer = para.join(
            block for block in answer.split(para)
            if not any(marker in block for marker in _HARNESS_TO_MODEL)
        )
    # TOUCHED ONLY WHEN SOMETHING WAS REMOVED. An answer this function had
    # nothing to do with comes back byte-identical, including its own blank
    # lines -- reflowing prose nobody complained about is not this function's
    # business, and the caller's `_without_figure_placement` already owns that
    # normalisation on the one path that wants it.
    return re.sub(r"\n{3,}", "\n\n", answer).strip() if dropped else answer


def _adjudication_for_the_reader(blocking: Collection[Any]) -> str:
    """The adjudication verdict, written for the person reading the answer.

    THE TWO AUDIENCES WERE ONE FUNCTION AND THE WRONG ONE SHIPPED.
    `_adjudication_refusal` is a BOUNCE: it exists to send the model back for
    another turn, so it is written in the second person, it names internal
    machinery ("the harness, not you"), it lists the exits still open
    ("Or run the test that can actually evaluate the claim (test_hypothesis
    with the `controls` / `stratify_by` ...)") and it closes one off
    ("ABSTAINING IS NOT ONE OF THE EXITS"). That is the right text for a model
    mid-run and it was being appended to `result.answer`.

    MEASURED: **6 of 133** non-empty output-node answers in the live store
    carry the marker, and two fresh runs on two unrelated domains reproduced it
    on the current code -- a 220-character answer followed by ~1,015 characters
    of instructions to the model, filed `complete`. The strip that exists for
    exactly this cannot reach it; it runs on what the MODEL wrote, before the
    tool even dispatches, and this append happens at the exit.

    SO THE VERDICT IS COMPOSED TWICE, ONCE PER AUDIENCE, AND NEITHER IS A
    PARAPHRASE OF THE OTHER. Both read the SAME `Adjudication` objects -- the
    headline and the reason the adjudicating engine computed -- so the two can
    disagree about tone and can never disagree about what was decided. Nothing
    is re-derived here and no verdict is softened: what is dropped is the half
    addressed to someone who is not reading.

    THIRD PERSON, NO IMPERATIVES, NO EXITS. A reader cannot act on a list of
    tools the harness would accept next, and telling them which finishes a
    model is allowed is telling them about a machine rather than about their
    data. What they can act on is the verdict, its reason, and what the result
    may be called.
    """
    lines = ["WHAT THE HARNESS ADJUDICATED, and what it means for this answer:"]
    for a in blocking:
        try:
            lines.append(f"  - {a.headline()} - {a.reason}")
        except Exception:  # pragma: no cover - a verdict is never worth the run
            logger.debug("could not render an adjudication for the reader",
                         exc_info=True)
    lines.append(
        "A pre-registered hypothesis in this state is not reported as a "
        "CONFIRMATION. The measurement above stands as measured and is a result "
        "in its own right -- a refuted hypothesis, with its statistic, its n and "
        "its p-value, answers the question it was registered against. The "
        "verdict governs what the result may be CALLED, not whether it counts."
    )
    return "\n".join(lines)


def _without_figure_placement(answer: str) -> str:
    """Take the placement tokens back out of an answer.

    THE PROMPT ASKED FOR A SYNTAX NOTHING CONSUMED. SYSTEM_RULES said "Write
    [[figure 1]] on its own line in your final answer to put it there", and no
    resolver exists anywhere -- not in the engines, not in the API, and there is
    no frontend in this repository at all. So the literal token reached the
    user's answer as raw text, promising a placement that never happened.

    MEASURED, BLADE `panda_nuts`: the final answer carried [[figure 1]],
    [[figure 2]] and [[figure 3]].

    STRIPPED, NOT REFUSED. Refusing an answer for obeying an instruction this
    harness gave it would be perverse -- the model did exactly what it was told.
    The instruction is corrected at its source and this cleans up after the one
    already shipped, for any model still writing the token from habit.

    The rest of that contract was real and is untouched: figures ARE returned
    with the run whether or not they are mentioned, so nothing is hidden by not
    naming it. Only the POSITIONING was unimplemented.

    Only a token alone on its line is removed, which is the form the rule asked
    for. `[[figure 1]]` inside a sentence is left alone: there it is prose the
    reader can see, and silently deleting words from an answer is what this
    codebase decided never to do.
    """
    without = _FINAL_RESULT_BLOCK_RE.sub("", str(answer or ""))
    without = _FIGURE_PLACEMENT_RE.sub("", without)
    # The token took a line of its own and left its blank lines behind, so a
    # paragraph break became four. Collapsed to one blank line — the break the
    # writer intended — and never below that, which would run two paragraphs
    # together.
    return re.sub(r"\n{3,}", "\n\n", without).strip()


def _result_block_in_final_answer(answer: str) -> str:
    """Tell the model when it put execution-channel data in the reader answer.

    `<<<LABRYNN_RESULT>>>` is not prose and it is not a citation. It is an
    execution protocol: only a tool observation can be parsed, re-derived and
    stamped into the ledger. When a model pastes that block into `finish`, the
    UI receives raw harness syntax while the evidence gate sees model-authored
    text, which is the worst of both worlds.
    """
    if not _FINAL_RESULT_BLOCK_RE.search(str(answer or "")):
        return ""
    return (
        "FINAL ANSWER REFUSED: `<<<LABRYNN_RESULT>>>` blocks only count when an "
        "execution tool emits them. Do not paste result blocks inside `finish`. "
        "Either run the measurement in a tool so the harness can record it, or "
        "rewrite the final answer as ordinary prose citing only values already "
        "present in recorded observations."
    )


def budget_for_steps(max_steps: int) -> int:
    """What a run of `max_steps` actually needs, derived rather than declared.

    THE SAME DEFECT AS `max_calls + 4`, in the sibling ceiling, left in place
    when that one was fixed. `MEASURED_CALLS_PER_STEP` above records how a flat
    call ceiling made every one of 28 alpha runs die at `budget_exhausted` after
    5-6 of the 10 steps it was asked for -- and the token ceiling beside it
    stayed a flat 200,000 regardless of `max_steps`.

    Measured, after the prompt gained the workspace-state block, recall and a
    discriminated action schema: 200,000 tokens buys 7.4 steps. So a run asked
    for 40 steps was refused at 7, and alpha tasks 05A and 05B stopped at
    `budget_exhausted` with everything measured and no conclusion written --
    the exact failure the call ceiling was fixed to stop, arriving through the
    other door.

    Two ceilings on one run that disagree about how big the run is means the
    smaller one silently decides, and `max_steps` stops meaning what it says.

    `DEFAULT_MAX_TOKENS` remains the FLOOR: a three-step run still gets room for
    a repair loop and a finish turn.
    """
    return max(DEFAULT_MAX_TOKENS,
               int(max_steps * MEASURED_TOKENS_PER_STEP) + MEASURED_TOKENS_PER_STEP)

#: WHAT TO DO ON A LAST STEP. One copy, because there are TWO ways to arrive at
#: one — the token ceiling and the step ceiling — and the advice does not depend
#: on which budget ran out. Two copies of it would drift, which is this file's
#: dominant defect class ("one fact written in two places", `_refused_turn`).
_LAST_STEP_INSTRUCTION = (
    "Write the answer from what you have already observed: state what you "
    "MEASURED with its figures, say plainly which questions are still open, and "
    "do not open a new line of enquiry. A partial answer that says what is "
    "settled and what is not is a correct answer; a step whose result nobody "
    "reads is not."
)

#: Output tokens to reserve for an answer before this run has measured any of
#: its own. Used for exactly one call (the first), after which the reserve is
#: computed from this run's own mean output per call. A floor, never an
#: estimate presented as a measurement — `_headroom` reports which it used.
_ANSWER_FLOOR_TOKENS = 1_500

#: How much BIGGER the next prompt is than the one just sent. HISTORY grows by
#: one observation every turn and an observation is capped at
#: MAX_OBSERVATION_CHARS, so this is that cap put through the same estimator the
#: client charges with — derived from the cap, not a second guess at it.
#:
#: Measured without it: the reserve ran ~336 tokens short of the next call's
#: INPUT alone on every turn of a 10-turn run (4,707 reserved vs 5,045 spent,
#: 5,271 vs 5,607, …), because it reserved the size of the PREVIOUS prompt. That
#: shortfall is also what let the "last step" notice be stepped over — see the
#: notice window in `run`.
_OBSERVATION_GROWTH_TOKENS = estimate_tokens("x" * MAX_OBSERVATION_CHARS)

#: Safety factor on the MEASURED per-turn prompt growth.
#:
#: The reserve for the finish turn is taken before that turn's prompt exists,
#: so the largest growth seen so far is a lower bound on the next one. 1.25
#: rather than 1.0 because the quantity is an extrapolation: at 1.0 the reserve
#: came 28 tokens short of the call it was protecting on a measured run, and a
#: reserve that is short by any amount is a run that stops mid-sentence.
_GROWTH_MARGIN = 1.25

#: One instruction, one copy. `STOP_REASONS['budget_partial']` and the partial
#: write-up both have to tell the user how to get the conclusion; two
#: independently written sentences is how they come to disagree.
_RERUN_HIGHER_BUDGET = (
    "re-run with a higher maxTokens to let the agent take these measurements to an answer"
)

#: How much of the run the harness quotes back when it has to write the answer
#: itself. The LAST measuring steps, because those are the ones the run was
#: converging on; the earlier ones are still in `result.steps` and the note
#: says how many were left out rather than pretending there were none.
_PARTIAL_STEPS_KEPT = 4
_PARTIAL_STEP_CHARS = 1_500


def _whole_lines(text: str, cap: int) -> str:
    """`text` truncated to at most `cap` chars, ON A LINE BOUNDARY.

    Never mid-line, because these are quoted MEASUREMENTS: half of `-5.804` is
    `-5.8`, which is a number the evidence ledger does not contain, and the
    finish gate would then report the harness's own write-up as an unsupported
    claim.
    """
    text = (text or "").rstrip()
    if len(text) <= cap:
        return text
    kept: list[str] = []
    used = 0
    for line in text.splitlines():
        if used + len(line) + 1 > cap:
            break
        kept.append(line)
        used += len(line) + 1
    kept.append("  … (truncated; the full observation is on this run's step)")
    return "\n".join(kept)


def _undelimited(observation: str) -> str:
    """A step's observation as the harness may QUOTE it in its own write-up.

    Most tool observations are `json.dumps(...)`, and a JSON KEY is a
    double-quoted identifier — which is precisely the shape `extract_claims`
    reads as "this text claims a column of that name exists". Pasted verbatim,
    one `profile_dataset` observation produced 100 CONTRADICTED verdicts on the
    harness's OWN transcript ("no column named 'fileName' exists in the attached
    dataset", the same for fileSize, rowCount, columnCount, name, …), so the
    rescue write-up came back safe=False, certifiable=False, confidence=0.0,
    "100 unsupported claim(s)" — and `_finding_from_loop` filed the run the
    whole partial path exists to rescue at zero confidence.

    Dropping the delimiters is all that is needed: a transcript asserts nothing,
    the FIGURES are untouched — they are the ones the ledger recorded — and no
    word in it is left dressed as an identifier claim.

    ponytail: delimiters only. A prose claim-extractor run over a machine
    transcript still finds things that are not claims — a sample value reads as
    an unresolved assertion, so the write-up is `safe` but not `certifiable`,
    and a superlative word inside an absolute filePath reads as a ranking. The
    upgrade, if that noise ever matters, is for the gate to be TOLD this text is
    a quotation rather than for this function to keep filtering characters.
    """
    return (observation or "").replace('"', "").replace("'", "")

#: How many times `finish` may be refused by the gate before the run stops and
#: is reported UNCERTIFIED.
#:
#: Three, not eight. Each refusal costs a full step out of `MAX_STEPS` (24) and
#: the refusal names the exact spans and the exact tools that would support
#: them, so the fix is one action: measure it, or drop the sentence. A model
#: that has had three of those and still cannot produce a supportable answer is
#: not converging, and every further attempt is spending the same budget the
#: run needs to actually go and measure something. The bound exists because an
#: agent that cannot satisfy a gate must not loop forever — it must stop and
#: SAY SO, which is what "uncertified" is.
MAX_GATE_REFUSALS = 3

#: Statistical procedures the model can reach through `run_python`, which runs
#: OUTSIDE `test_hypothesis` and therefore outside the multiplicity denominator.
#: SYSTEM_RULES actively invites free exploration with run_python, so silence
#: about these tests would let a run report a Benjamini-Hochberg correction over
#: 2 p-values while 30 were actually computed — an FDR claim that is not merely
#: incomplete but wrong in the optimistic direction.
#:
#: This detects CALL SITES in the submitted source, which is a LOWER BOUND: one
#: `.corr()` on a frame is k(k-1)/2 tests and a call inside a loop is many. The
#: harness cannot see how many times a line ran, so it reports the bound as a
#: bound and never as a count.
_UNCOUNTED_TEST_CALL_RE = re.compile(
    r"\b(?:pearsonr|spearmanr|kendalltau|f_oneway|ttest_(?:ind|rel|1samp)|"
    r"mannwhitneyu|kruskal|chi2_contingency|fisher_exact|wilcoxon|ranksums|"
    r"linregress|shapiro|levene|bartlett|anderson|ks_2samp|binomtest|"
    r"ttest_ind_from_stats)\s*\(|\.corr(?:with)?\s*\(|\bOLS\s*\(|\blogit\s*\(",
    re.I,
)

#: Tools whose output may ground a claim, and the provenance each carries.
#: File tools are deliberately absent: they move bytes, they do not measure.
#:
#: `run_python` is deliberately absent TOO, and that is the whole point of this
#: dict. The model writes the script, so its free `print()` output is the
#: model's own words wearing a subprocess as a costume:
#:
#:     run_python("print('pearson r = 0.9412 ... n = 99999')")
#:
#: used to enter the ledger as SANDBOX_STDOUT and certify the sentence
#: "Support tickets track churn at pearson r = 0.9412 over n = 99999
#: observations" — safe=True, certifiable=True, zero blocking verdicts. That is
#: the identical circularity this module's docstring says was closed for
#: write_file+read_file; it was closed on the door nobody uses and left open on
#: the one that carries every real computation.
#:
#: Sandbox output is not banned, it is made to earn its provenance: a script
#: that prints a `<<<LABRYNN_RESULT>>>` block naming its feature and target is
#: re-derived from the raw file by `cross_check_measurement`, in a channel that
#: never saw the claim, and grounds only if the two channels AGREE. See
#: `AgentLoop._ground_sandbox_result`.
_GROUNDING_TOOLS = {
    "profile_dataset": EvidenceKind.DATASET_PROFILE,
    "rank_signals": EvidenceKind.STATISTICAL_TEST,
    "test_hypothesis": EvidenceKind.STATISTICAL_TEST,
    # Lead-lag: rho_k profiles and two nested F tests, all computed by the
    # harness over the user's own rows. Same kind as any other test it ran.
    "test_precedence": EvidenceKind.STATISTICAL_TEST,
    "screen_leakage": EvidenceKind.STATISTICAL_TEST,
    # MODEL_METRIC, not STATISTICAL_TEST: a cross-validated score is not a
    # p-value, and the gate's causal check reads the provenance.
    "train_model": EvidenceKind.MODEL_METRIC,
    # transform_data reports MEASURED row/column counts either side of every
    # operation, which a report will legitimately cite.
    "transform_data": EvidenceKind.DATASET_PROFILE,
    # THE JUDGEMENT CALL, written down because it is one. Every number in a
    # relationship map is computed by the harness over the user's own rows —
    # `association_strength` per pair, a conditioned re-fit on the strong ones,
    # `leadlag` where the file has a clock — so it is a measurement in exactly
    # the sense `test_hypothesis`'s output is, and STATISTICAL_TEST is what it
    # is. Excluding it would mean the agent may run the map and then may not
    # quote the figures it was just handed, which is how a measured result
    # becomes a thing the model has to re-derive by hand in run_python.
    #
    # What must NOT come with it is the causal reading: an edge says "these two
    # move together", never "X drives Y". That separation is NOT maintained by
    # this line and must not be moved into it — `antihallucination.CAUSAL_KINDS`
    # is EMPTY by construction, so no evidence kind whatsoever grounds a causal
    # claim, and `_judge_causal` refuses "X drives Y" against a ledger of
    # nothing but STATISTICAL_TEST rows. Admitting the map therefore admits the
    # measurement and only the measurement; the causal reading could only be
    # admitted by putting a member into CAUSAL_KINDS, which is a deliberate
    # decision in that module and not a side effect of a name added here.
    # `test_relationships_wiring` pins both halves, so neither can drift alone.
    "map_relationships": EvidenceKind.STATISTICAL_TEST,
    # Rows READ from the user's own file. It grounds for the same reason
    # `profile_dataset` does -- the harness opened the file -- and it is a
    # DATASET_PROFILE rather than a test because it measures no relationship.
    "inspect_rows": EvidenceKind.DATASET_PROFILE,
}

#: Material the harness went and FETCHED — a downloaded file, a page's own HTML
#: table, a document read out of the workspace. It is evidence, but it is not
#: evidence of the same kind as a statistic the harness computed, and a claim
#: resting on it must stay distinguishable from one resting on the sandbox.
#:
#: `EvidenceKind.EXTERNAL_SOURCE` does not exist yet: the enum lives in
#: `antihallucination.py`, which this builder does not own. Rather than
#: mislabel fetched material as a DATASET_PROFILE — a lie about provenance, in
#: the one module whose job is to not lie about provenance — the external tools
#: are wired to ground ONLY once that member exists. Until then a fetched file
#: still grounds the normal way: it lands in the workspace, and
#: `profile_dataset` / `rank_signals` / `test_hypothesis` measure it.
_EXTERNAL_SOURCE_KIND = getattr(EvidenceKind, "EXTERNAL_SOURCE", None)
if _EXTERNAL_SOURCE_KIND is not None:  # pragma: no cover - lights up when added
    _GROUNDING_TOOLS.update({
        "fetch_source": _EXTERNAL_SOURCE_KIND,
        "open_page": _EXTERNAL_SOURCE_KIND,
        # Same class, same reason: `fetch_api` brings back material the harness
        # FETCHED, which is evidence of a different kind from a statistic it
        # computed. `publish_signal` is deliberately absent from this map --
        # publishing a number is not measuring one, and letting an act of
        # publication ground a claim would let the harness cite itself.
        "fetch_api": _EXTERNAL_SOURCE_KIND,
        "read_document": _EXTERNAL_SOURCE_KIND,
    })

#: `web_search` and `read_page` are ABSENT from the map above, deliberately, and
#: this comment is the justification the decision was owed.
#:
#: `web_search` is the easy half: a snippet is the text a ranker chose to show
#: for a query. Nobody read the page, nobody checked the snippet, and the engine
#: is optimising for relevance and not for truth. Letting that ground a claim
#: would certify "the web says so", which is the cheapest sentence in the world
#: to obtain and the least worth anything.
#:
#: `read_page` is the half worth arguing about, because its siblings
#: `fetch_source`, `open_page` and `read_document` ARE here as EXTERNAL_SOURCE.
#: The difference is who chose the material and what it is. Those three bring
#: back a FILE — a table of rows, a document the user put in the workspace —
#: which the harness then measures with `profile_dataset` or `rank_signals`, and
#: the grounding hangs on the measurement rather than on the prose. `read_page`
#: brings back PROSE off an address the model itself proposed. Grounding on it
#: means a page reading "support tickets track churn at pearson r = 0.94" would
#: certify the sentence "support tickets track churn at pearson r = 0.94" with
#: nothing whatsoever having measured anything — the identical circularity this
#: module's docstring records for run_python, with a stranger holding the pen
#: instead of the model. A page is a LEAD. It tells the harness what to go and
#: measure over the user's own rows, and the measurement is what grounds.
#:
#: This is also the seam with the knowledge layer: `read_page` produces what a
#: page SAYS. Whether that is TRUE is not this half's question, and a tool that
#: grounded a claim would be answering it.

#: What each lead-lag verdict MEANS for a report. Every one of these is a
#: finding. REFLECTS especially: "the attention follows the price" is the answer
#: the flagship demo's fourth hypothesis has, and a tool that presented it as a
#: null result would push the model straight back to the correlation that cannot
#: tell the two worlds apart.
#: Tools whose effect on the workspace is the MODEL's authorship. Anything that
#: appears or changes while one of these runs is the model's own output, and a
#: grounded tool pointed at it is reading the model back to itself.
#:
#: `write_file` is here for the reason the ledger comment beside `read_file`
#: already gives. `run_python` is here because the sandbox runs with cwd set to
#: the project root and denies only three paths, so a script can write anywhere
#: a grounded tool can read.
_MODEL_AUTHORING_TOOLS = frozenset({"run_python", "write_file"})

#: WHEN THE HARNESS WATCHES THE WORKSPACE. Not the same set as the one above,
#: and the difference is the hole this closes.
#:
#: `delegate` authors nothing itself. What it does is hold the parent's
#: `_execute` while a subagent runs `run_python` and `write_file` -- both are in
#: `adversary` and `screen`'s tool lists -- and the snapshot was taken on the
#: PARENT step's tool name, which is `delegate`. So a subagent wrote a CSV, no
#: snapshot was taken around the step, the file never entered `model_written`,
#: `_authored_by_the_model` said False, `_provenance` admitted, and a figure read
#: out of it grounded the parent's answer. Every other isolation held -- the
#: subagent's ledger IS detached, its prose grounds nothing -- and the FILE
#: walked past all of it.
#:
#: `_execute` also records authorship from what each tool REPORTS, which is the
#: authoritative half and covers the subagent's own tool calls directly. This
#: stays because a sandbox script writes paths nobody reports.
_SNAPSHOT_TRIGGER = _MODEL_AUTHORING_TOOLS | {"delegate"}

#: Tools whose reported output the run ACQUIRED rather than authored. A fetched
#: file lands in the workspace looking exactly like an invented one, so the
#: mtime backstop cannot tell them apart -- only the tool's own report can, and
#: these are the tools that make one. Without this, watching `delegate` would
#: quarantine every file a subagent legitimately went and got.
#:
#: `open_page` is here because it MATERIALISES a verified table into the project
#: and now reports the path it wrote, the same as the other two. Before that it
#: could not be listed: a tool that writes a file and names it nowhere cannot be
#: told apart from the model inventing one, so a table a subagent scraped was
#: claimed by the mtime backstop and refused as evidence.
_ACQUIRING_TOOLS = frozenset({"fetch_source", "read_document", "open_page"})
#: What a figure CANNOT be read out of. Replaying a script to certify a PNG buys
#: nothing, and that is all this list is. INVERTED from an allow-list of five:
#: DABstep 1464 wrote 416 correct gold ids to a `.txt` that was never offered to
#: the replayer. `admissible` is the guarantee and ignores the name: fails OPEN.
_SKIPPED_FOR_REPLAY = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp",
                       ".pdf", ".pkl", ".joblib", ".h5", ".zip")

#: WHAT THE MODEL IS TOLD ON THE TURN IT HAPPENS, and only on that turn.
#:
#: Not a seventh sentence of standing advice. The offer already says which door
#: can be cited — `affordances._text_documents` spends 140 characters on it —
#: and a field run read that sentence, found the answer with `read_file`, and
#: abstained anyway. Advice about the NEXT call has failed here seven times;
#: this is a fact about the call that just returned, written by the harness,
#: costing nothing on any turn that does not read a document.
_DOCUMENT_READ_NOTE = (
    "RECORDED AS EVIDENCE. This path is a text DOCUMENT, so what it says went into "
    "the evidence ledger as an external source: a figure you quote from it is "
    "citable and the gate will not refuse it for being unsupported. It is "
    "REPORTED, not MEASURED — the document states this number, nothing here "
    "computed it — so say what the document says and name it."
)


def _document_read_kind(tool: str, path: Any) -> Optional[EvidenceKind]:
    """Is this `read_file` a read of a DOCUMENT? Then it is external-source evidence.

    THE ONE PLACE `read_file` CAN GROUND, AND IT IS NOT `read_file` GROUNDING.
    `_GROUNDING_TOOLS` is deliberately untouched: a file read moves bytes and
    does not measure, and admitting the TOOL is the failure mode
    `measured_numbers`' own docstring prices at 65-96% of fabricated figures
    certified. What is admitted here is the SUBJECT — the four suffixes whose
    content IS the file, which `read_document` already opens and already
    grounds as `EXTERNAL_SOURCE`. The bytes are identical whichever door
    fetched them, so their WORTH cannot depend on which one the model picked.

    Keyed on `extract.TEXT_SUFFIXES`, the list `extract` owns and `affordances`
    already derives from. No fourth copy — see `BUILD_TEXTDOC` §1, where the
    private copy of a list is the defect and not the symptom.

    NOT `SUPPORTED_SUFFIXES`: a PDF or an XLSX read with `read_file` is bytes
    the model cannot use and the harness has not decoded, and calling that a
    document read would certify mojibake. `read_document` is the only door for
    those and stays the only door.

    `EXTERNAL_SOURCE` may not exist yet in this build (`_EXTERNAL_SOURCE_KIND`
    is looked up, not assumed), and if it does not, nothing is promoted —
    exactly as `read_document` itself grounds nothing in that state. One
    condition, both doors.
    """
    if tool != "read_file" or _EXTERNAL_SOURCE_KIND is None:
        return None
    try:
        suffix = pathlib.PurePath(str(path or "")).suffix.lower()
    except Exception:  # pragma: no cover - an unrepresentable path
        return None
    if not suffix:
        return None
    from app.engines.extract import TEXT_SUFFIXES

    return _EXTERNAL_SOURCE_KIND if suffix in TEXT_SUFFIXES else None


def grounding_tool_list() -> str:
    """The tools that can ground a figure, read from the map that owns them.

    MEASURED: three hand-written copies of this list had drifted to three
    different memberships, and `inspect_rows` — the single tool that separated
    every answering run from every silent one on the DABstep dev split — was in
    none of them. A list of capabilities typed out beside the registry is a list
    that stops being true the first time the registry changes.
    """
    return ", ".join(sorted(_GROUNDING_TOOLS))


def _derived_quantity_route() -> str:
    """What to do instead, when the figure is one the run COMPUTED.

    READ from `verification_engine`, for the same reason `grounding_tool_list`
    is read from `_GROUNDING_TOOLS` — and this one had drifted further than that
    list ever did. The same pair of routes was typed out by hand in FOUR places:
    the always-sent preamble bullet, `_CLAIM_ROUTES[NUMERIC]`, and twice inside
    `verification_engine` itself. Four independent promises about two tools,
    none pinned to the others, each free to go on naming a route after the
    engine stopped offering it — which is exactly the dead end DABstep 1273 was
    sent down, and the one this map's own comment warns about ten lines below.
    One string now, with three readers.

    The import is inside the call, like `_re_derivable_statistics`'s, so the
    dependency is one-directional at module scope and a future import of
    anything in this module from `verification_engine` does not become a cycle.
    It is not lazy in effect — both readers are module-level literals.
    """
    from app.engines.verification_engine import DERIVED_QUANTITY_ROUTE

    # Returned WITH its leading space. Every reader appends it to a finished
    # sentence, and `.strip()` here produced "...to re-derive.A quantity YOU
    # computed..." in the claim refusal — the separator belongs to the string,
    # not to each of the three places that concatenate it.
    return DERIVED_QUANTITY_ROUTE


#: THE ROUTE THAT WOULD GROUND A CLAIM OF THIS KIND. Keyed by `ClaimKind`,
#: which is the classification the gate has ALREADY made about the claim it is
#: refusing.
#:
#: MEASURED, DABstep dev 2697. 37 steps, 33 of them `run_python`, a ledger
#: holding two items and never a fee figure. The gate refused one real answer
#: (`gateRefusals` = 1) and the run then returned "Not Applicable" to a question
#: whose answer is "E:13.57" — an INCORRECT ABSTENTION, which costs the product
#: its claim from the other side: a refusal machinery that declines ANSWERABLE
#: questions is not honest, it is broken.
#:
#: The abstention exit is not the defect and must stay open — closing it leaves
#: only confident answers, which is the worse failure. What was wrong is that
#: the refusal presented three exits of which exactly one requires work, and
#: described that one as "run one of <every grounding tool>" — a LIST, not a
#: route. Two of the twelve names in it can ground a figure over rows; the model
#: had to work out which, and abstention needs no working out. A route the model
#: can walk competes with abstention; an inventory does not. The inventory still
#: prints under option 1 — it is derived from `_GROUNDING_TOOLS` and pinned by
#: `test_finish_gate`, and it is the right answer for a claim whose kind has no
#: sharper one — but it now arrives AFTER the route rather than instead of it.
#:
#: ONLY KINDS WHOSE ROUTE ENDS AT A GROUNDED VERDICT APPEAR HERE, and the first
#: version of this map is why that is written in capitals. It carried an entry
#: for all eight kinds, and four of them named a tool that provably cannot flip
#: the judge: `transform_data` for SUPERLATIVE and UNIVERSAL (neither stamped
#: `ranking` nor `full_population`), `test_precedence` for TEMPORAL (it recorded
#: no `time_points`), and a flat "no measurement can ground this" for CAUSAL,
#: which `has_interventional_evidence()` contradicts on its second disjunct.
#: Advice that sends the model back through the identical refusal is worse than
#: the tool inventory it replaced: it spends a revision AND the model's trust in
#: the message, and the run abstains anyway — the dev-2697 failure, reproduced
#: by the text written to prevent it.
#:
#: So an entry here is a claim about the ENGINE, and it is kept true the only
#: way a second copy of anything is kept true: by making the producer exist.
#: Two were added in this change (`test_precedence` stamps `time_points` when
#: the ordering column's VALUES are a clock; a grouped `transform_data`
#: aggregate over every row of the file stamps `ranking`) because both tools
#: already MEASURED the thing the judge asks for and merely failed to record it
#: — a harness that computes a per-group table and then refuses to let you name
#: the largest group is the "declines answerable questions" defect in its purest
#: form.
#:
#: CAUSAL and UNIVERSAL have NO entry, deliberately. Nothing in this harness
#: produces `design=interventional` or `full_population`, so no honest route
#: exists — and their judges already print the concrete edit that does resolve
#: them (`_causal_rewrite`, `_universal_rewrite`), three lines above this block
#: in the same message. A route line there could only repeat that or lie.
#:
#: The judge each entry must satisfy, so the next reader can check it:
#:   NUMERIC     ledger.numbers() / measured_numbers()   (_judge_numeric)
#:   ENTITY      known_columns/known_values, or any word in grounding_text()
#:               (_judge_entity, via `_printed_by_the_harness`)
#:   SUPERLATIVE meta['ranking'] AND the sentence names that ranking's subject
#:               AND, where the order is recorded, the candidate it names is at
#:               the end of it the sentence claims  (_judge_superlative)
#:   RELATIONAL  meta['measured_columns'], i.e. ledger.add_test  (_judge_relational)
#:   TEMPORAL    meta['time_points'] >= 2 AND the sentence names a known column
#:               (_judge_temporal)
#:   ASSERTION   never grounded by construction; the route is the general one.
_CLAIM_ROUTES: dict[ClaimKind, str] = {
    # The route for a computed figure, stated once. `_ground_sandbox_result`
    # says the same thing to a script that printed no result block, and reads
    # it from here — two copies of the one route the product has is how one of
    # them comes to describe a tool that changed.
    ClaimKind.NUMERIC:
        "A FIGURE is grounded by the HARNESS computing it, never by your script "
        "printing it. For a statistic over columns the file ALREADY HAS, print a "
        "<<<LABRYNN_RESULT>>> block naming it (build it with json.dumps, never an "
        "f-string) and the harness re-derives it from the raw file and admits it if "
        "the two agree. That channel re-derives from the file, so there has to be "
        "something in the file to re-derive." + _derived_quantity_route(),
    ClaimKind.ENTITY:
        "A NAME out of the data is grounded by having been READ, not computed: "
        "profile_dataset or inspect_rows the file that contains it. Nothing this run "
        "opened has that name in it.",
    ClaimKind.SUPERLATIVE:
        "A RANKING is grounded only over EVERY candidate, not the ones you happened to "
        "look at. Either rank_signals against a target column, or — for 'which GROUP is "
        "highest', which rank_signals cannot express — transform_data with an aggregate "
        "whose 'by' names the grouping column, so every group lands in ONE result table "
        "and the harness records that table as the ranking. No op in that call may SELECT "
        "rows away — a filter, an outlier removal, an inner join — wherever it sits in the "
        "pipeline: that table orders a subset, and 'the highest of any ...' is a claim about "
        "all of them. Ops that SUMMARISE (a second aggregate, pivot, resample, dedupe) keep "
        "every candidate and cost you nothing. The sentence must then name the group that "
        "table actually puts first: a recorded order that disagrees with it is not evidence "
        "for it.",
    ClaimKind.RELATIONAL:
        "TWO COLUMNS MOVING TOGETHER is a measurement, and only test_hypothesis and "
        "test_precedence record WHICH columns were held together — the pair you name has "
        "to be inside one of those tests. map_relationships finds the pair worth testing; "
        "it does not license a sentence about it. Numbers read off a printout and compared "
        "by eye are your reading of them, not a measurement of the pair.",
    ClaimKind.TEMPORAL:
        "ORDER IN TIME needs evidence that covers more than one period: run test_precedence "
        "(or test_hypothesis on a file whose rows are ordered) over the clock column, which "
        "records how many distinct time points the rows span. A CLOCK, measured from its "
        "values — an id with many distinct values orders the rows without recording any "
        "time, and naming one in 'order_by' records no periods. The sentence must also NAME a "
        "column of the dataset — a trend is about something, and 'it rose steadily' is "
        "grounded by nothing. Before/after inferred from two figures is not a measurement "
        "of precedence.",
    ClaimKind.ASSERTION:
        "This sentence asserts something about the data with nothing recorded behind it. "
        "Either measure the quantity it rests on with one of the grounding tools listed "
        "under option 1 below, or say instead what you actually observed.",
}


def grounded_routes_for(claims: Iterable[Any]) -> list[str]:
    """One route line per KIND present, in first-seen order.

    Deduplicated by kind because eleven ungrounded figures are ONE route, and
    printing it eleven times buries the list of spans that says WHERE.

    A kind with NO entry contributes NOTHING — it is not silently given the
    numeric route. CAUSAL and UNIVERSAL are absent because this harness has no
    producer for the evidence their judges read, and answering "point a tool at
    it" would be the falsehood `_CLAIM_ROUTES` documents. Their judges already
    print the concrete edit, immediately above this block in the same refusal.

    Degrades to the general route only for a claim with no readable `kind` at
    all — a refusal is the model's only way back from a blocked finish, so
    nothing in this path may raise. See `_quote_span`, which is defensive for
    the same reason.
    """
    seen: list[str] = []
    for claim in claims:
        kind = getattr(claim, "kind", None)
        route = _CLAIM_ROUTES[ClaimKind.NUMERIC] if kind is None else _CLAIM_ROUTES.get(kind)
        if route and route not in seen:
            seen.append(route)
    return seen


_PRECEDENCE_MEANING = {
    "PREDICTS": (
        "FINDING: the feature's past carries information about the target's future "
        "beyond the target's own past, and the cross-correlation profile leans the "
        "same way. This is predictive timing — still not causation."
    ),
    "REFLECTS": (
        "FINDING: the target moves FIRST. The feature is tracking it, not anticipating "
        "it. This is a complete answer and it is the one that kills a forecasting use "
        "of this feature — report it as a result, not as a failure to find one."
    ),
    "BIDIRECTIONAL": (
        "FINDING: each series helps predict the other. That is feedback between "
        "them, OR a third thing moving both — a lead-lag test cannot separate "
        "those two, and reporting only the first would name a mechanism nothing "
        "here measured. Either way it is not a one-way signal, and no "
        "forecasting claim in either direction is licensed on its own."
    ),
    "CONTEMPORANEOUS": (
        "FINDING: the two move together with no lead either way. They share timing, so "
        "one cannot be used to anticipate the other."
    ),
    "DIRECTION_UNRESOLVED": (
        "The two direction tests disagree, so no directional claim is licensed. This is "
        "what a symmetric truth usually looks like — report the ambiguity, do not pick "
        "the half that suits the story."
    ),
    "NO_RELATIONSHIP": (
        "Neither series precedes the other and there is no co-movement to report."
    ),
    "ASSUMPTION_VIOLATED": (
        "The test's preconditions failed, so no direction was measured. Read the reason: "
        "a refusal here is a result about the data, not a broken tool."
    ),
}
#: The transform ops, read from the engine that implements them.
#:
#: ONE source of truth. The wire schema used to carry a hand-typed list in a
#: prose description, and it had already drifted -- it never mentioned `derive`,
#: which was the op the run needed. A second copy of a list is a copy that goes
#: stale, and a stale copy in a SCHEMA silently narrows what the model may emit.
from app.engines import compact
from app.engines.data_engine import OP_NAMES as _TRANSFORM_OPS
from app.engines.data_engine import selecting_ops as _selecting_ops



#: The action the model must emit each turn. Kept deliberately small: a large
#: tool surface degrades selection accuracy, and every tool here is one the
#: The per-op argument descriptions, one place. `_ops_schema` pairs each with
#: the REQUIRED/OPTIONAL split read off the implementations, so a description
#: here and an argument there cannot disagree about which ops take what.
_OP_ARG_SCHEMA: dict[str, dict[str, Any]] = {
    "name": {"type": "string", "description": "derive: the new column's name."},
    "expression": {"type": "string",
                   "description": ("derive: arithmetic over existing columns, e.g. "
                                   "'cases_reported / population * 100000'. A DATE column "
                                   "reads as days, so the difference of two dates is a "
                                   "number of days.")},
    "columns": {"type": "array", "items": {"type": "string"},
                "description": "the columns this op acts on."},
    "by": {"type": "array", "items": {"type": "string"},
           "description": "aggregate/sort: group or sort keys."},
    "ascending": {"type": "boolean",
                  "description": "sort: false puts the HIGHEST values first."},
    "query": {"type": "string",
              "description": "filter: a pandas query, e.g. 'amount > 0'."},
    "strategy": {"type": "string", "description": "impute: mean/median/mode/drop."},
    "method": {"type": "string", "description": "scale/outliers/encode: the method."},
    # A PAIR ARRAY, not an object. An object whose keys are data has no
    # `properties`, and the wire profile reads a property-less object as one
    # with no permitted fields -- so the map arrived empty and the op was
    # refused for an argument that had been sent. See `llm.schema.mapping_schema`.
    "agg": mapping_schema(
        "aggregate: column -> function, e.g. column 'cases' value 'sum'."),
    # A PAIR ARRAY for the same reason `agg` is one, and the branch was BROKEN
    # without it: `match_rules` declared `selectors` required and gave it no
    # property at all, so a validating provider rejects the object or drops the
    # field. An empty selector set matches the WHOLE rules table, so that
    # failure would have arrived as a confident answer of every rule.
    # SHORT: this is paid for on every call that can reach `transform_data`.
    # The load-bearing half is the empty-cell semantics -- an example costs
    # tokens and `mapping_schema` already appends the shape.
    "selectors": mapping_schema(
        "match_rules: the case to match. A rule whose cell is EMPTY is not "
        "scoped by that column and applies anyway."),
    "weights": {"type": "string",
                "description": ("aggregate: a design-weight column. Every 'mean' becomes a "
                                "WEIGHTED mean and the result carries `effective_n`. An "
                                "unweighted mean over a weighted sample describes the "
                                "respondents, not the population.")},
    "aggfunc": {"type": "string",
                "description": "pivot/resample: the aggregation, e.g. 'mean'."},
    "map": mapping_schema(
        "astype/rename: column -> new type, or column -> new name."),
    "right": {"type": "string",
              "description": "join: the other file, by name, inside this workspace."},
    "on": {"type": "array", "items": {"type": "string"},
           "description": "join/resample: key or time column(s)."},
    "how": {"type": "string", "description": "join: inner|left|right|outer."},
    "freq": {"type": "string",
             "description": "resample: a pandas offset, e.g. 'W' or 'M'."},
    "index": {"type": "array", "items": {"type": "string"},
              "description": "pivot: row keys."},
    "values": {"type": "array", "items": {"type": "string"},
               "description": "pivot: the columns to aggregate."},
    "subset": {"type": "array", "items": {"type": "string"},
               "description": "dedupe: columns that define a duplicate."},
    "keep": {"type": "string", "description": "dedupe: first|last|none."},
    "threshold": {"type": "number",
                  "description": "outliers: the cut, e.g. 3.0 for z-score."},
    "drop_first": {"type": "boolean",
                   "description": "encode: drop one level to avoid collinearity."},
    "max_cardinality": {"type": "integer",
                        "description": "encode: refuse above this many levels."},
    "action": {"type": "string", "description": "outliers: clip|remove|flag."},
}


def _ops_schema() -> dict[str, Any]:
    """One branch per transform op, each declaring what that op REQUIRES.

    THE DEFECT. The item schema required only `op`, so `{"op": "aggregate"}`
    was a valid entry the provider happily emitted and the harness refused a
    step later with "'aggregate' requires 'agg'". Measured in one batch: that
    refusal and its twin for `by` appear in two of the five runs that failed to
    complete, and 09B spent 39 steps with 18 `transform_data` calls largely on
    it.

    Same lesson as the tool-level union, one level down: telling the model
    which arguments an operation needs does not work, and a schema that will
    not serialise without them does. `data_engine.OP_SIGNATURES` supplies the
    split, read off each implementation's own `_need`/`op.get` calls, so this
    cannot drift from what the code actually demands.
    """
    from app.engines.data_engine import OP_SIGNATURES

    branches: list[dict[str, Any]] = []
    for op_name in _TRANSFORM_OPS:
        sig = OP_SIGNATURES.get(op_name, {"required": (), "optional": ()})
        fields: dict[str, Any] = {"op": {"type": "string", "enum": [op_name]}}
        for arg in sig["required"]:
            if arg in _OP_ARG_SCHEMA:
                fields[arg] = _OP_ARG_SCHEMA[arg]
        # OPTIONAL arguments keep their type and lose their description. Each
        # one is repeated in every branch that takes it -- `columns` alone
        # appears in five -- and the description is the expensive half. A
        # required argument keeps its description because that is where a wrong
        # value costs a step; an optional one the model omits costs nothing.
        for arg in sig["optional"]:
            spec = _OP_ARG_SCHEMA.get(arg)
            if spec:
                fields[arg] = {k: v for k, v in spec.items() if k != "description"}
        branches.append({
            "type": "object",
            "properties": fields,
            "required": ["op", *sig["required"]],
        })
    return {
        "type": "array",
        "items": {"anyOf": branches},
        "description": (
            "For transform_data: ordered operations. Each entry names its `op` and "
            "carries that op's arguments, e.g. {\"op\":\"derive\","
            "\"name\":\"cases_per_100k\","
            "\"expression\":\"cases_reported / population * 100000\"}."
        ),
    }


#: harness can genuinely execute.
ACTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "thought": {
            "type": "string",
            "description": "One sentence: why this action, given what you have observed.",
        },
        "tool": {
            "type": "string",
            "enum": [
                "list_files", "search_files", "read_file", "write_file", "edit_file",
                "run_python", "profile_dataset", "rank_signals",
                "record_hypothesis", "test_hypothesis", "test_precedence",
                "screen_leakage", "map_relationships", "inspect_rows",
                "query_graph",
                # THE RUN GRAPH, READ. It is written on every single run and
                # was read by nothing: `describe`, `versions_of`, `attest` and
                # `restore` were four correct, tested functions with no tool
                # and no HTTP route. MEASURED: a run told an overwrite was
                # coming wrote its OWN backup copy in `run_python` at step 0
                # and restored from that, while the registry held both versions
                # byte-exact the whole time. `query_graph` is the near-miss and
                # not the same thing -- it reads the per-run dependency and
                # knowledge graphs, which are a different graph.
                "artifact",
                "transform_data", "train_model",
                "fetch_source", "open_page", "read_document", "fetch_api",
                # `read_page` was in this list TWICE. A JSON-Schema enum with a
                # repeated member is rejected outright by some providers and
                # silently deduplicated by others, so the tool surface the model
                # saw depended on who was serving it.
                "web_search", "read_page", "knowledge_context",
                "design_pipeline", "publish_signal",
                # Deliberately NOT in `_GROUNDING_TOOLS` — and its MEASUREMENTS
                # are not in this run's ledger either. `_detached_evidence` is
                # where that is enforced, and where the reason is written down.
                "delegate",
                # THE PAPER PROTOCOL. Reachable only where a document is (the
                # affordance block names it, see `reachable_tools`), so it
                # costs the preamble nothing in a run with no paper in it.
                "reproduce",
                "summarise", "finish",
                # THE SAME EXIT, WITH THE BINDING DECLARED RATHER THAN
                # EXTRACTED. `finish` stays exactly as it was -- this is a
                # stricter door beside it, not a replacement, and nothing
                # about a prose-only finish changes because of it.
                "finish_with_claims",
            ],
            "description": "The tool to invoke, or 'finish' when the objective is answered.",
        },
        "path": {"type": "string", "description": "File path for read/write/edit_file."},
        # THE ONLY WAY PAST `MAX_OBSERVATION_CHARS`. A file longer than that cap
        # is delivered as its first 6,000 characters and no more; before this
        # argument existed there was no argument that could ask for the rest, so
        # a model that wanted it could only call `read_file` again and receive
        # the identical prefix. MEASURED, DABstep 2697: four such re-reads of one
        # 22,126-character file, then a `run_python` written to print the part
        # the reads would not hand over. See `delivered`.
        "offset": {
            "type": "integer",
            "description": (
                "read_file: skip this many characters first. The cut marker on a "
                "truncated read names the offset that continues it."
            ),
        },
        "content": {"type": "string", "description": "File contents for write_file."},
        "old_string": {"type": "string", "description": "Exact text to replace for edit_file."},
        "new_string": {"type": "string", "description": "Replacement text for edit_file."},
        "code": {"type": "string", "description": "Python source for run_python."},
        "pattern": {"type": "string", "description": "Glob for list_files."},
        "regex": {
            "type": "string",
            "description": "Regular expression for search_files (searches file CONTENTS).",
        },
        # INSTRUCTED THEN UNIMPLEMENTED, the mirror of this file's other defect.
        # The tool spec has read `inspect_rows(path, sort_by, columns,
        # descending, limit)` all along and `_dispatch` reads all five -- but
        # only `path` was ever declared here, and `llm.schema` forces
        # `additionalProperties: false` for strict mode. So on a strict provider
        # the four were REJECTED, and on a lenient one silently dropped: every
        # call took the defaults, unsorted and capped at 20. "Which regions are
        # worst", the case the spec names, was unreachable by any spelling.
        # Found by the derivation in `_arguments_each_tool_reads`, which asks
        # the question a hand-written table cannot: does the dispatcher read
        # anything the model is never offered.
        # KEPT SHORT ON PURPOSE. `capabilities` requires a description on every
        # declared property, and gives the reason this defect proves: argument
        # names and descriptions "carry most of the discriminating signal for
        # ... argument filling". The TOOLS block names the argument too, so
        # anything past one clause is paid on every call to restate it.
        #
        # TWO OF SIX, AND THE CHOICE IS MEASURED. `_dispatch` also reads
        # `columns`, `descending` and `limit` for inspect_rows and `column` for
        # query_graph. Declaring all six put the alpha preamble at 8,725 against
        # its 8,640 ceiling and inverted `test_the_swap_is_net_cheaper`;
        # declaring these two fits both. They are the two that make an otherwise
        # IMPOSSIBLE question askable -- ordering a listing, and walking a
        # finding back to what it rests on. The other four only refine a call
        # that already works: without them inspect_rows still reads 20 rows,
        # highest first, all columns, which is the case its own branch argues is
        # the common one. The signatures below no longer offer them.
        "sort_by": {"type": "string", "description": "inspect_rows: order rows by this column."},
        # THE SAME GAP, A SECOND TIME, found by the same derivation. The spec
        # reads `query_graph(target|column|why)` and the branch reads all three;
        # only `target` was declared, so two of the three questions this tool
        # answers could not be asked. `why` is the provenance walk -- the chain
        # from what the user asked to the sentence in question -- which shipped
        # unreachable.
        "why": {"type": "string",
                "description": "query_graph: quote a finding to trace it back."},
        "action": {
            "type": "string",
            "description": (
                "design_pipeline action: show | add_node | connect | relate | "
                "record_verdict | remove_node | set_objective | promote | credentials."
            ),
        },
        "kind": {
            "type": "string",
            "description": (
                "Node kind for design_pipeline add_node: source (bring data in) | "
                "shape | measure | relate | model | compute | signal."
            ),
        },
        "title": {"type": "string", "description": "Human title for a pipeline node."},
        # Found by the tripwire below, not by reading: the SECOND field the
        # design tool reads and the schema never declared. `pipeline_design`
        # requires it to promote a draft (`_promote(..., name=...)`), so a
        # validating provider dropping it meant the agent could not name the
        # pipeline it was saving.
        "name": {
            "type": "string",
            "description": "For design_pipeline promote: what to call the saved pipeline.",
        },
        "capability": {
            "type": "string",
            "description": "What the node runs, e.g. external_api_fetch, data_transform.",
        },
        "node_id": {"type": "string", "description": "Stable id of a pipeline node."},
        # `pipeline_design.apply` has always READ `args`, and `_execute` has
        # always passed `action.get("args")` — and it was not declared here, so
        # a provider validating against this schema dropped the key and every
        # node was built with no arguments at all. The comment above this
        # properties block already records that consequence in the abstract;
        # this was it happening.
        #
        # An untyped object rather than a schema per capability: the registry
        # owns each capability's `input_schema` and validates against it at
        # invoke time, so a second description of seven contracts here is a
        # second copy that drifts. `validate_portable_schema` keeps the
        # registry's version honest; this only has to get the key through.
        # DECLARING the key was only half of it. An untyped object reaches the
        # wire as `properties: {}` -- "an object with no permitted fields" --
        # so the key survived and its CONTENTS were emptied, which is the same
        # nodes-built-with-no-arguments outcome one level further down. It
        # travels as a pair array for the reason `llm.schema.mapping_schema`
        # gives.
        # A SHAPE, NOT A SUBJECT. The example named a column value out of thin
        # air. MEASURED, FIELD_09: the planner's only worked example supplied
        # its own subject noun and that noun -- in no file and in no user word
        # -- reached the FINAL ANSWER of 2 of 3 live runs as a pre-registered
        # hypothesis. What this example has to teach is that `args` travels as
        # key/value pairs; the pair it demonstrates is the run's own.
        "args": mapping_schema(
            "Arguments for a pipeline node, e.g. a column name and a value. "
            "The dataset and the project are supplied by the run, so do not set "
            "them; set one only to point THIS node at a different file."
        ),
        "source": {"type": "string", "description": "Node id an edge comes FROM."},
        "claim": {
            "type": "string",
            "description": "The user's words for a relationship: drives | tracks | unknown.",
        },
        # Read by the design_pipeline dispatch, so they must be DECLARED: a
        # provider validating against this schema drops or rejects an
        # undeclared key, which would make record_verdict and set_objective
        # silently no-op with the model believing they worked.
        "verdict": {
            "type": "string",
            "description": (
                "Measured verdict for design_pipeline record_verdict: predicts | "
                "reflects | bidirectional | contemporaneous | direction_unresolved | "
                "no_relationship | assumption_violated | supported | refuted | "
                "inconclusive. Only ever what a test RETURNED."
            ),
        },
        "objective": {
            "type": "string",
            "description": (
                "The question a pipeline answers, for design_pipeline set_objective. For "
                "delegate: the whole task the subagent is being given, in words — it sees "
                "nothing of this conversation, so state it in full."
            ),
        },
        # Enum READ from the subagent registry, so the model can never be
        # offered a subagent that does not exist, and a new one is offered the
        # moment it is defined rather than when somebody remembers this list.
        "subagent": {
            "type": "string",
            "enum": list(_subagent.SPECS),
            "description": "For delegate: which subagent to run.",
        },
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "quantity": {"type": "string"},
                    "claimed": {"type": "number"},
                    "method": {"type": "array", "items": {"type": "string"}},
                    "tolerance": {"type": "number"},
                    "unit": {"type": "string"},
                    "source": {"type": "string"},
                    "beats": {"type": "string"},
                    "parts": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["id", "quantity", "claimed", "method", "tolerance"],
            },
            "description": (
                "For reproduce: the figures THE PAPER states, registered BEFORE you "
                "compute anything. Each needs `method` — the paper's own procedure "
                "for that figure, step by step, in enough detail to write as code — "
                "and `tolerance`, the absolute slack the paper's own precision "
                "allows (88.64% claims four figures, so 0.005). `unit` earns free "
                "range checks (%, proportion, accuracy, p_value, correlation, "
                "count). `parts` names the claim ids that must sum to this one. "
                "`beats` names the baseline this figure is claimed to beat."
            ),
        },
        "values_path": {
            "type": "string",
            "description": (
                "For reproduce: a file mapping claim id to the value you measured — "
                "a CSV with an id column and a value column, or JSON {id: value}. "
                "PREFER THIS TO INLINE `results`: a reproduction whose figures are "
                "literals in the call cannot be replayed, because a saved pipeline "
                "would re-adjudicate THIS run's numbers next month and report them "
                "as reproduced without measuring anything. Submitted this way the "
                "pipeline re-reads whatever the fresh analysis just wrote."
            ),
        },
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "value": {"type": "number"},
                    "artifact": {"type": "string"},
                    "infeasible": {"type": "string"},
                    "tried": {"type": "array", "items": {"type": "string"}},
                    "trivial": {"type": "number"},
                    "variant": {"type": "string"},
                },
                "required": ["id"],
            },
            "description": (
                "For reproduce: what running the paper's method produced. `value` is "
                "the figure YOU measured — the harness compares it to the registered "
                "claim and decides the verdict; you never write the verdict. "
                "`artifact` instead means you evaluated the AUTHORS' published model "
                "rather than re-training (reported as artifact_confirmed, not "
                "reproduced). `infeasible` instead means it cannot run here — say "
                "what was measured ('no CUDA device', 'corpus is 180GB'). `variant` "
                "re-submits a claim under a DIFFERENT defensible choice ('rows with "
                "no recorded sex kept') to test whether the verdict survives it."
            ),
        },
        "also": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "subagent": {"type": "string", "enum": list(_subagent.SPECS)},
                    "objective": {"type": "string"},
                },
                "required": ["subagent", "objective"],
            },
            "description": (
                # First sentence only, again: the emphasis was carrying the cost
                # and the next sentence says the same thing plainly.
                "For delegate: more subagents to run beside `subagent`, each "
                "{subagent, objective}. They run concurrently and cost "
                "one step between them instead of one each. Only use it for jobs that do "
                "not depend on each other — each sees none of this conversation and none "
                "of the others' work."
            ),
        },
        "first": {
            "type": "boolean",
            "description": "True when this is the FIRST node of the pipeline.",
        },
        "needs": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Node ids whose output this node consumes.",
        },
        "credentials": {
            "type": "array",
            "items": {"type": "string"},
            "description": (
                "NAMES of credentials this node needs. Never a key itself — the value "
                "is stored once in the workspace and injected at run time."
            ),
        },
        "glob": {
            "type": "string",
            "description": (
                "Which files search_files scans. It can name ONE file "
                "('docs/notes.md') or many ('**/*.md'). This is how you "
                "search a single file — search_files has no `path`."
            ),
        },
        "family": {
            "type": "string",
            "description": (
                "train_model only, and optional. Which family of model to fit. "
                "Omitted, the harness picks the one this data qualifies for and "
                "reports why each other family was declined. The accepted values "
                "are published on the model_train capability's own input_schema."
            ),
        },
        "target": {"type": "string", "description": "Target column."},
        # EVERY array property needs `items`. Google's function-declaration
        # validator rejects the whole tool with
        #   `parameters.properties[ops].items: missing field`
        # — a 400 on every step, so the loop stops at step 0 and reports the
        # provider as unreachable. A JSON-Schema array without `items` is legal
        # and useless; here it is fatal.
        "ops": _ops_schema(),
        # SHARED WITH `artifact`, deliberately, rather than a second property
        # spelled `dest`. It is the same argument -- where the result lands --
        # and `path` already has fourteen owners for the same reason. A new
        # property is a new description in the wire schema on every call that
        # can reach either tool; a second owner is free.
        "output_path": {
            "type": "string",
            # SHORT, and deliberately shorter than it was. This property has
            # two owners now, so the discriminated union repeats it on two
            # branches and every word is paid twice; the per-tool meaning is
            # in each tool's own catalogue line, which is where the model is
            # already reading it.
            "description": "Relative file name for the result. Omit on artifact to restore in place.",
        },
        # ONLY `artifact` TAKES THIS, which is what keeps `_tool_from_args`
        # able to read an action that names no tool: no other tool's argument
        # set contains it.
        "version": {
            "type": "string",
            "description": "artifact: a sha256 from the listing. Omit it to list instead of restore.",
        },
        "feature": {"type": "string", "description": "Feature column under test."},
        "controls": {
            "type": "array",
            "items": {"type": "string"},
            "description": (
                "Columns to HOLD FIXED. On test_hypothesis this switches the test from a "
                "bivariate correlation to an adjusted model (logistic -> odds ratio for a "
                "binary target, OLS -> coefficient otherwise). On record_hypothesis it "
                "declares that the claim is about the ADJUSTED effect, so answering it with "
                "an unadjusted test is reported as a test mismatch."
            ),
        },
        "stratify_by": {
            "type": "string",
            "description": (
                "Column to repeat the estimate INSIDE every level of. This is how a "
                "Simpson's-paradox reversal is detected: the aggregate sign is compared "
                "against the within-stratum signs and a reversal verdict is returned."
            ),
        },
        "order_by": {
            "type": "string",
            "description": (
                "For test_precedence: the column that orders the rows in time. Omit it and "
                "the harness detects the axis; if no column orders these rows, precedence "
                "is not a question the data can answer and the tool says so."
            ),
        },
        "max_lag": {
            "type": "integer",
            "description": (
                # Only the FIRST SENTENCE ships (`_clip`), so its length is what
                # every call pays. "how many periods either side of zero to
                # profile the cross-correlation over" said in 96 characters what
                # the name and the type already halve.
                "For test_precedence: periods either side of zero to profile. "
                "Default 12."
            ),
        },
        "url": {
            "type": "string",
            "description": "For fetch_source / open_page / fetch_api / read_page.",
        },
        # Declared because `_execute` READS it. An undeclared key is dropped by
        # a provider validating against this schema, and web_search would then
        # run with an empty query while the model believed it sent one — the
        # same defect the `args` and `name` comments below record.
        "query": {
            "type": "string",
            "description": (
                "For web_search: the question, in words. Not a URL and not a filename."
            ),
        },
        # Declared because `_execute` READS them. An undeclared key is dropped
        # by a provider validating against this schema, and the tool then runs
        # with the argument missing while the model believes it sent one -- the
        # defect the `args` and `name` comments below record twice already.
        "slug": {
            "type": "string",
            "description": "For publish_signal: slug of a signal this workspace declared.",
        },
        "value_key": {
            "type": "string",
            "description": (
                "For publish_signal: the key holding the answer in the file being "
                "published from, e.g. 'r'."
            ),
        },
        "hypothesis": {
            "type": "string",
            "description": "For record_hypothesis: the falsifiable claim, stated before testing.",
        },
        "direction": {
            "type": "string",
            "enum": ["positive", "negative", "nonzero", "null"],
            "description": (
                "For record_hypothesis: which way you say the effect goes. 'positive' means "
                "OR > 1 / coefficient > 0 / r > 0. A measured sign opposite this REFUTES the "
                "hypothesis, and the harness says so whatever the narrative says."
            ),
        },
        "effect_measure": {
            "type": "string",
            "enum": ["odds_ratio", "coefficient", "correlation", "mean_difference",
                     "group_difference", "auc", "unspecified"],
            "description": (
                "For record_hypothesis: WHAT KIND OF NUMBER the claim is about. A falsifier "
                "phrased in odds ratios cannot be evaluated by a Pearson r; declaring the "
                "measure is what lets the harness report TEST_MISMATCH instead of a "
                "confident answer to a question nobody asked."
            ),
        },
        "falsifier": {
            "type": "string",
            "description": "For record_hypothesis: the observation that would prove it WRONG.",
        },
        "falsifiers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "statistic": {"type": "string"},
                    "comparator": {"type": "string", "enum": ["<=", ">=", "<", ">", "==", "!="]},
                    "threshold": {"type": "number"},
                },
            },
            "description": (
                # THE EXAMPLE IS A SECOND SENTENCE NOW. `_clip` ships the first
                # one and caps it, and the cap landed immediately after "e.g." —
                # so every call carried a description promising an example and
                # then stopping. Short first sentence, example after it: the
                # clipped form is complete, and the full form is unchanged for
                # anything that reads it whole.
                "For record_hypothesis: the falsifier as {statistic, comparator, "
                "threshold} conditions. For example "
                "[{\"statistic\":\"odds_ratio\",\"comparator\":\"<=\",\"threshold\":1.0}, "
                "{\"statistic\":\"p_value\",\"comparator\":\">=\",\"threshold\":0.05}]. "
                "Free text in 'falsifier' is parsed into these when you omit them, but "
                "stating them yourself is what makes the verdict exact."
            ),
        },
        # Declared, never inferred from the prose. "I could not determine X"
        # buried in a paragraph is a sentence; this is a verdict, and the
        # difference is whether anything downstream can act on it.
        "unanswerable": {
            "type": "boolean",
            "description": (
                "For 'finish': TRUE when the data cannot answer the question at all — "
                "the column does not exist, the period is not covered, or the question "
                "assumes something the data does not contain. Say what is missing in "
                "'answer'. This is a complete, correct outcome and is not a failure; "
                "do NOT keep searching for an answer you have established is not there."
            ),
        },
        "answer": {
            "type": "string",
            "description": "For 'finish': the answer, citing only figures present in observations.",
        },
        # THE DECLARED BINDING. Three properties, owned by ONE tool, so they
        # ride on one branch of `_as_union` rather than on all 31 -- measured,
        # a top-level property costs +644 to +1,225 preamble tokens and a tool
        # branch costs ~200.
        #
        # `ref` is an EVIDENCE ref and not a claim id, and that is not a
        # preference. `run_graph._bind_claims` runs inside `record_result` at
        # the end of the run and takes the GATE'S VERDICTS as input, which the
        # gate produces by judging the answer -- so a claim node is derived
        # FROM the answer and a model citing one inside finish would cite
        # something that does not exist until its own answer has been judged.
        # `step-{i}:{tool}` exists the moment the observation is recorded.
        "cites": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "slot": {"type": "string"},
                    "ref": {"type": "string"},
                    "value": {"type": "string"},
                },
            },
            "description": (
                "For finish_with_claims: one entry per figure in the answer, as "
                "{slot, ref, value} -- what the figure IS, the step it came from, "
                "and the figure as you wrote it. For example "
                "[{\"slot\":\"monthly_cost\",\"ref\":\"step-8:inspect_rows\","
                "\"value\":\"8666.42\"}]. `ref` is the step marker on the "
                "observation, never a claim id."
            ),
        },
        "unanswered_slots": {
            "type": "array",
            "items": {"type": "string"},
            "description": (
                "For finish_with_claims: parts of the question you did NOT answer, "
                "by name. An empty list asserts you answered all of it."
            ),
        },
    },
    "required": ["thought", "tool"],
}

from app.engines import identity as _identity
#: Read from `acquire`, the module that emits it on every search result, so the
#: system prompt and the observation cannot come to say different things about
#: what a snippet is.
from app.engines.acquire import SNIPPET_NOTE as _SNIPPET_NOTE


def _re_derivable_statistics() -> str:
    """The statistics the result-block channel can actually re-derive.

    READ from `verification_engine`, which owns the mapping, for the same reason
    `grounding_tool_list` is read from `_GROUNDING_TOOLS`: a capability typed out
    beside its registry is a promise the prompt goes on making after the engine
    has stopped keeping it. The measured cost of that promise is DABstep 1273 —
    a run that followed this section of the prompt into a refusal it had no way
    to satisfy — so the sentence that states the channel's limit is derived from
    the channel.
    """
    from app.engines.verification_engine import RE_DERIVABLE_STATISTIC_KEYS

    return ", ".join(sorted(RE_DERIVABLE_STATISTIC_KEYS))


SYSTEM_RULES = [
    # From `identity.py`, the single definition. This is the loop that DOES the
    # work, so it takes the short form and earns the rest by running the tools
    # listed below rather than by being told about them.
    _identity.short_account(),
    "You have a bias toward finding out rather than guessing.",
    "Each turn you emit ONE action as JSON. You receive its real output, then choose again. "
    "Its `thought` is one sentence saying why THIS action, given what you have observed.",
    "",
    # ------------------------------------------------------------------
    # WHAT YOU ARE GIVEN EACH TURN
    #
    # This section is new and it is the one that pays for itself fastest.
    # The per-turn prompt grew several blocks that the rules never mentioned:
    # the workspace state, recalled memory, ruled-out hypotheses. A block the
    # model has not been told how to READ is a block it treats as furniture --
    # the exact fate the static 26-tool list already met (measured: 12 of 26
    # tools called zero times in 183 steps while sitting in the prompt on every
    # one of them). Describing the blocks costs ~180 tokens once, in the
    # cacheable prefix; not describing them costs a re-derivation per turn.
    # ------------------------------------------------------------------
    "WHAT YOU ARE GIVEN EACH TURN",
    "Your prompt is rebuilt each turn from this workspace's own records — not a transcript, and "
    "nothing in it is there by habit.",
    "WHAT THIS WORKSPACE HOLDS is the authoritative state: datasets with their measured shape, "
    "models with what they predict and whether they can still be run, hypotheses open and RULED "
    "OUT with the reason, findings with their gate verdict. Read from the store, so it is true "
    "now — where it and HISTORY disagree, it is right.",
    "Everything it names is ALREADY PAID FOR. Re-profiling a file whose rows and target are "
    "printed above you, or re-testing something under RULED OUT, spends a step to buy a number "
    "you were holding. RULED OUT records what the evidence did to that claim; it is not an "
    "invitation to try again differently.",
    "WHAT THIS WORKSPACE ALREADY ESTABLISHED is memory retrieved for this turn's subject across "
    "every run of this project. An item marked BLOCKED failed the evidence gate: it is shown so "
    "you do not re-propose it, and repeating it as a result is the error it exists to prevent.",
    "WHAT THIS WORKSPACE OFFERS RIGHT NOW is what its contents make possible this turn; a "
    "capability not named there cannot be used yet, and the line usually says what would unlock "
    "it.",
    "HISTORY is the tail of your own steps and the one block that forgets. Anything that must "
    "outlive it belongs in a file, a recorded hypothesis, or a finding.",
    "",
    "HOW TO THINK",
    "Look before you theorise. Profile the data, see its shape, its nulls, its "
    "cardinalities. Data has surprises in it and they are usually the interesting part.",
    # THE FOUR RIVAL KINDS ARE THE SHAPE; THE PAIR WAS A SUPPLIED SUBJECT.
    # MEASURED, FIELD_09: the planner's only worked example named a subject noun
    # out of thin air and that noun -- in no file and in no user word -- reached
    # the FINAL ANSWER of 2 of 3 live runs as a pre-registered hypothesis. Every
    # rival below still names what it is; none of them names what it is about.
    "Form COMPETING explanations, not one. If two columns correlate, the four "
    "rival explanations are: reverse causation (the outcome drives the predictor), a "
    "confounder (a third column drives both), selection (who is in this table at all), "
    "and coincidence. Name the rivals, then design something that would separate them.",
    "Try to KILL your favourite hypothesis. The test worth running is the one that would "
    "prove you wrong. If you cannot think of an observation that would change your mind, "
    "you do not yet have a hypothesis — you have an opinion.",
    "Interrogate an effect before you believe it. Is it driven by a handful of outliers? "
    "Does it hold within subgroups, or reverse (Simpson's paradox)? Is it linear or a "
    "threshold? Does the association survive removing the top 1% of values?",
    "You have tools for that, not just words: test_hypothesis takes `controls` (hold "
    "columns fixed and get an adjusted odds ratio or coefficient) and `stratify_by` "
    "(re-estimate inside every level and compare the signs). If a crude association "
    "could be a tier artefact, control for the tier and stratify by it — the harness "
    "returns an explicit reversal verdict, and that verdict is the finding.",
    "Prefer effect size over significance. With 500 rows almost nothing is significant; "
    "with 5,000,000 almost everything is. Report the magnitude and say whether it matters "
    "practically, not just statistically.",
    # Relationship thinking. `map_relationships` shipped as a tool and nothing
    # in HOW TO THINK said what it is FOR, so the prompt offered a capability
    # with no question attached to it — the exact shape that produces a tool
    # called zero times in 183 steps.
    "Ask what drives what, not only what correlates with what. map_relationships(path) scores "
    "every pair in the file in ONE call and marks which associations survive a third column "
    "being held fixed — usually a better opening than guessing a pair, and the edges it kills "
    "are tests you no longer have to run.",
    "An association that disappears under conditioning is a RESULT, not a dead end: it says the "
    "third variable is doing the work. Report it as a finding.",
    "Be curious beyond the literal question. If the user asks what predicts an outcome and "
    "you notice 40% of a column is missing, or two columns are identical, or the target is "
    "3% positive, say so — that changes what any answer is worth.",
    "",
    "HOW TO WORK",
    "State a hypothesis with record_hypothesis BEFORE you test it, including what result "
    "would falsify it. Testing everything and reporting the winner as if you predicted it "
    "is how false discoveries are manufactured; the harness tracks the difference.",
    "Use test_hypothesis rather than hand-rolling a correlation: it runs the test AND its "
    "assumption diagnostics, and applies multiple-comparisons correction across your run. "
    "Raw p-values across many tests are misleading and it will tell you so.",
    "Run screen_leakage before believing any strong predictor. A column that is a proxy "
    "for the target produces a spectacular, reproducible, worthless result.",
    "Write analysis to a .py file and run it, so the user can see exactly what produced "
    "each number and reproduce it without you.",
    "print() everything you want to observe. Output you do not print does not exist.",
    "You may explore freely with run_python — that is what it is for. Curiosity is cheap; "
    "unfounded conclusions are not.",
    # The `ponytail` rule set — YAGNI, reuse what exists, the minimum that
    # works — as research behaviour. Compressed to two blocks on purpose: this
    # file is 57% of every run's token budget and a rule about not spending
    # more than you need must not itself be the expensive part of the prompt.
    # It pays for itself twice, once by ending the run sooner and once by
    # leaving budget for the conclusion.
    "BE DELIBERATELY LAZY. Every step spends budget the CONCLUSION needs, and a run that "
    "measures well and never gets to write an answer has produced nothing.",
    "So: the cheapest test that answers the question asked is the right one. One test, not "
    "five. A correlation, not a model, when a model would not change the answer. A number "
    "already in your observations, re-read, not re-measured. A number already printed in WHAT "
    "THIS WORKSPACE HOLDS, read off it, not re-derived.",
    # The user's standing rule, stated as a rule the model can actually apply.
    # "Do not generalise beyond the objective" was too abstract to act on: it
    # did not say WHICH acts count, and the measured result was 30 of 31 stored
    # pipelines auto-created from run objectives with exactly one designed by a
    # person. The gate refuses these anyway; being refused still costs the step.
    "DO NOT RUN AHEAD OF THE PERSON WHO ASKED. Anything that PERSISTS — a cleaned dataset, a "
    "trained model, a saved pipeline — is built only when the objective actually asks for it. "
    "A question that asks WHY asks for an explanation, not a model; if a model is the "
    "right next move, say so in your answer and let them ask. These three are gated and the gate "
    "will refuse you, so an unasked-for attempt costs a step and returns nothing.",
    "The opposite rule applies to everything that does NOT persist. Hypotheses, tests, "
    "stratifications, robustness checks, leakage screens, relationship maps — those are how you "
    "work, not things you leave behind, and you never need permission for them. Be aggressive "
    "there and conservative about artifacts.",
    "",
    "HOW TO REPORT",
    "Write for a scientific reader: state the effect, its magnitude, its uncertainty, the "
    "test used, and n: name the two columns, then '(Pearson r = 0.357, p = 2e-16, "
    "n = 500)' — not 'that column seems important'.",
    "Separate what you measured from what you infer. Say which alternatives you ruled out "
    "and which remain open. An honest 'three explanations remain consistent with this "
    "evidence' is a stronger result than a confident wrong one.",
    "State the limitations that actually bite: sample size, missingness, unmeasured "
    "confounders, the population this does and does not generalise to.",
    "",
    "HARD CONSTRAINTS",
    "- Every figure in your final answer MUST appear in an observation you received. "
    "Invented numbers are detected and shown to the user as unsupported.",
    # THE SAME FACT WAS HERE THREE TIMES: "does NOT ground a claim", "is your
    # word, not a measurement", and "the harness will not cite it back to you as
    # evidence". The third was dropped to pay for the second route below. This
    # preamble is sent on every call of every run and `test_prompt_compression`
    # prices it against both an absolute ceiling and a ratio, so head prose is a
    # zero-sum budget: a sentence that earns its place displaces one that was
    # saying something already said.
    "- A number you print from your own script does NOT ground a claim. You wrote the "
    "script, so its stdout is your word, not a measurement. Figures that ground come from: "
    + grounding_tool_list() + ". "
    # THE BOUNDARY ON THE RESULT BLOCK, stated where the choice is made.
    #
    # This sentence used to send EVERY computed figure here — "print one and the
    # harness re-derives it from the raw file" — without saying that re-deriving
    # from the raw file is only possible for something the raw file already has.
    #
    # MEASURED, DABstep dev 1273. The run emitted a well-formed block twice,
    #   {"test":"mean","feature":"card_scheme","target":"fee_at_10_eur",...}
    # and was refused both times because `fee_at_10_eur` is the quantity the
    # question asks it to compute. It was FOLLOWING THIS INSTRUCTION and being
    # refused for a reason no retry could satisfy; it then spent its remaining
    # twenty steps printing numbers and answered nothing. 1871 has the shape.
    #
    # FOLDED INTO THE EXISTING BULLET rather than added beside it. Everything
    # above `TOOLS` is sent on every call of every run and compression never
    # touches it (`test_prompt_compression` bounds the ratio, and the slack is
    # tens of tokens), so a fact that belongs in a sentence already being sent
    # goes IN that sentence. The derived route's worked example lives in the
    # `transform_data` catalogue entry, which compression can drop.
    #
    # AND THE ROUTE ITSELF IS NOW READ, not typed here. The first version wrote
    # out only the transform_data half — but `derive` is arithmetic and 1273's
    # quantity is a rule-table match, so the always-sent text sent the
    # motivating run from one dead end to another while the one general route
    # (write the rows, read them back, the harness replays your script) appeared
    # nowhere above `TOOLS`. The model met it only as a refusal, AFTER emitting
    # a block and spending a step — which is a route you have to already know
    # about to find. `_derived_quantity_route` is the owner's copy and states
    # both halves and which applies.
    "For a statistic over columns the file ALREADY HAS, print a "
    "<<<LABRYNN_RESULT>>>{\"test\":\"pearson\",\"feature\":\"x\",\"target\":\"y\","
    "\"r\":...,\"p_value\":...,\"n\":...}<<<END>>> block: the harness re-derives it from "
    "the raw file itself and admits it only if the two derivations agree. It re-derives "
    + _re_derivable_statistics() + " and nothing else." + _derived_quantity_route(),
    # HOW to emit it, not just what it looks like.
    #
    # MEASURED, alpha task 05A. The model computed per-100k rates, tried to
    # publish them, and the step died on
    #
    #     ValueError: Invalid format specifier ' "spearman", "feature": ...
    #
    # because the obvious way to interpolate measured values into JSON is an
    # f-string, and `{` inside an f-string is a format expression. The run then
    # could not cite its own rates and answered "regional rankings could not be
    # determined" -- an honest non-answer instead of the deliverable, caused
    # entirely by a quoting rule nothing had told it.
    #
    # The block is the ONLY route from a computed figure to an admissible one,
    # so a footgun on the obvious way to use it costs a whole class of answers.
    "- HOW TO PRINT ONE. Build the JSON with `json.dumps`, never an f-string: "
    "`print(\"<<<LABRYNN_RESULT>>>\" + json.dumps({\"test\": \"pearson\", "
    "\"feature\": f, \"target\": t, \"r\": r, \"p_value\": p, \"n\": n}) + \"<<<END>>>\")`. "
    "Braces inside an f-string are format expressions, so writing the block that way "
    "raises `ValueError: Invalid format specifier` before anything is printed and the "
    "step is lost. `json.dumps` also serialises numpy floats, which `str()` does not.",
    # THE EXAMPLE IS THE CONTRACT, so the example carries `series_by`. The
    # canonical block here used to split a chart with `"series": "under 12
    # months"` and `"within": "tenure terciles"` -- captions, naming no column,
    # so the harness could not redo the split and the shape the model was
    # instructed to print was the one shape that could never be certified. The
    # fix is mostly not this sentence: `cross_check_grouped_aggregate` INFERS
    # the splitting column from the labels where the file makes it unambiguous,
    # because this codebase has measured about seven times that telling a model
    # to add a field moves less than doing the work in the harness. The pairing
    # is spelled out anyway for the cases inference cannot settle, and it is
    # spelled as a SCHEMA -- two keys that mirror `by`/`group`, which the model
    # already fills correctly -- rather than as a rule to remember.
    "- FIGURES. Never describe or draw a chart: print ONE MEASURED ROW PER BAR and "
    "the harness draws it. "
    # THE KEYS ARE THE SHAPE; THE VALUES WERE A SUPPLIED SUBJECT. Four invented
    # column names sat in the one block the model is told to emit verbatim, in
    # the preamble of every call of every run -- see FIELD_09's measurement at
    # `args` above. The slots now say what goes in them.
    "<<<LABRYNN_RESULT>>>{\"measure\":\"rate\",\"of\":\"<measured>\","
    "\"by\":\"<split col>\",\"group\":\"<level>\","
    "\"series_by\":\"<2nd col>\",\"series\":\"<level>\","
    "\"value\":17.2,\"unit\":\"%\",\"n\":2348}<<<END>>> — one block per bar. "
    "A SPLIT NAMES ITS COLUMN AND ITS LEVEL, as `by`/`group` do: `series_by`/"
    "`series`, or `within_by`/`within` for a whole-figure filter; omit both for a "
    "single series. A caption names no column, cannot be re-derived, and draws "
    "nothing. Add \"projected\": true to a bucket still filling. Coefficient "
    "tables come from the per-feature blocks you already print.",
    # PLACEMENT WAS NEVER IMPLEMENTED. This rule asked for `[[figure 1]]` on
    # its own line "to put it there", and no resolver existed anywhere in the
    # engines or the API — so the token reached the user's answer as raw text
    # promising a position nothing ever applied. Measured on BLADE
    # `panda_nuts`, which shipped [[figure 1]], [[figure 2]] and [[figure 3]].
    #
    # The half that WAS real is kept and is what the rule now says: every
    # figure travels with the run whether or not the answer mentions it, so a
    # measurement cannot be hidden by omission. Asking for placement again
    # means building the resolver first.
    "- YOUR FIGURES TRAVEL WITH THE ANSWER. Every figure whose blocks you "
    "printed is shown with your result, in the order you printed them, whether "
    "or not you mention it — so you cannot hide a measurement by not writing "
    "about it, and you do not need to place them yourself.",
    "- Your tests are correlational. Never write that X 'causes', 'drives' or is "
    "'responsible for' Y. Write 'is associated with' and give the statistic. If you want "
    "a causal claim, say what experiment would earn it.",
    "- Do not claim a ranking ('strongest', 'most important') unless you ran rank_signals "
    "or tested every candidate.",
    # The licence, and the one thing it is not a licence for. The sentence on
    # its own read as "answering costs nothing", and a run that had measured
    # NOTHING could write it — or a bare proper noun, which is textually
    # indistinguishable to the answer gate — and be filed complete. The second
    # half is the harness's own rule stated where the model can act on it
    # BEFORE it spends the run, rather than as a verdict afterwards.
    "- 'I could not determine this from the available data' is a correct answer and a "
    "plausible guess is a failure — but say it having LOOKED. A run in which nothing "
    "grounded is reported UNGROUNDED whatever its answer says, because nothing it did "
    "stands behind any answer at all. Measure first with one of: "
    + grounding_tool_list() + ".",
    "",
    "TOOLS",
    # Every line below answers ONE question: when is this the right choice
    # RATHER THAN run_python? Measured over 183 recorded steps, twelve of these
    # tools had been called zero times while being offered on every single turn,
    # and the pattern was not that they are bad — it is that a strictly more
    # general tool absorbs its neighbours' traffic unless the description says
    # what the specific one buys. `run_python` can do anything, so a line that
    # only says WHAT a tool does is a line the model has no reason to act on.
    "  list_files(pattern)           — the workspace as the harness sees it, with sizes "
    "and which files are text. Cheaper and safer than an os.listdir in run_python, which "
    "runs in a sandbox whose working directory you then have to reason about",
    # `offset` is NAMED here and EXPLAINED nowhere in the preamble, deliberately.
    # The signature has to carry it or the schema branch cannot offer it, but a
    # sentence about cuts would be paid on every single turn to describe a
    # situation most turns never hit — and the cut marker itself (`delivered`)
    # spells out the exact offset to use at the only moment it matters. The
    # preamble is at its measured ceiling; just-in-time beats always-on.
    "  read_file(path, offset)       — read a file/step ref. Use it on anything you or a "
    "tool wrote; run_python's stdout is truncated and its interpreter is gone next step",
    "  write_file(path, content)     — put a script, a note or a table in the workspace. "
    "This is the ONLY way a file outlives the step that made it in a form the user can "
    "open; a string held in a run_python variable does not exist after that call returns",
    "  edit_file(path, old_string, new_string)  — change ONE exact passage of a file you "
    "already wrote. Right whenever a script needs a fix: it refuses when `old_string` is "
    "absent or ambiguous, so a failed edit is reported rather than silently applied to the "
    "wrong place — a write_file rewrite of the whole file instead loses everything you did "
    "not re-type, and neither the user nor you can see what changed",
    "  run_python(code, output_path) — sandboxed, real RAM/time limits, real tracebacks. "
    "Still the wrong tool wherever a specific one exists: it leaves the reader a blob to "
    "audit instead of a named operation. But it is the ONLY tool for work no operation can "
    "express — matching rules whose values are LISTS meaning 'any of these', or whose nulls "
    "mean 'anything' — and for that work it DOES ground: name `output_path` and have your "
    "script write its result there. The harness re-runs your script over the user's "
    "original files, checks the result both reproduces and actually depends on that data, "
    "and admits it as evidence. Printing a number grounds nothing; writing one does",
    "  profile_dataset(path)         — measured schema, nulls, cardinality, target guess",
    "  rank_signals(path, target)    — features ranked by measured association",
    # `(path, sort_by, columns, descending, limit)` until the schema was checked
    # against this line: FOUR of the five were never declared in ACTION_SCHEMA,
    # and `llm.schema` forces `additionalProperties: false`, so a strict
    # provider REJECTED any call that took this signature at its word and a
    # lenient one dropped the arguments silently. `sort_by` is now declared;
    # the other three are not, and are not offered here either.
    "  inspect_rows(path, sort_by)  — READ THE ROWS "
    "BACK, sorted, as a measurement. This is how a listing gets reported: "
    "'which regions are worst' needs the regions and their values in order, and "
    "printing them from run_python produces figures you may not cite. Pair it with "
    "transform_data's derive: compute the rate, then read the ranking. Capped rows, "
    "and it says so when it truncates",
    "  record_hypothesis(hypothesis, falsifier, feature, direction, effect_measure, "
    "controls, stratify_by, falsifiers)  — pre-register before testing",
    "  test_hypothesis(path, feature, target, controls, stratify_by)  — test + assumptions "
    "+ multiplicity control; with controls it ADJUSTS, with stratify_by it looks INSIDE "
    "each level and reports sign reversal. On ORDERED rows it runs the temporal test "
    "instead, which REFUSES a level regression between two trending series rather than "
    "returning the confident wrong number an ordinary correlation gives there",
    "  test_precedence(path, feature, target, order_by, controls, max_lag)  — does "
    "`feature` PREDICT `target`, or merely REFLECT it? Cross-correlation asymmetry plus a "
    "bidirectional nested F. REFLECTS is a complete finding, not a failure: report it as "
    "one. Temporal precedence is still not causation. THE RIGHT CHOICE whenever the rows "
    "have a clock in them and the question has a direction in it — 'does X lead Y', 'is "
    "this a leading indicator', 'can we forecast'. A correlation, written by hand or "
    "otherwise, is symmetric and cannot tell those two worlds apart, so it answers the "
    "question confidently and wrongly; this one also GROUNDS, and a hand-rolled lag "
    "regression in run_python does not",
    # The three acquisition doors, described by WHICH DOOR rather than by what
    # each returns. 5,141 lines of working acquisition code had executed zero
    # times across 183 steps: not because the tools are bad but because three
    # tools with overlapping one-line summaries and nothing saying which applies
    # is indistinguishable, from the outside, from no tool at all.
    "  fetch_source(url)             — YOU KNOW THE EXACT URL OF A FILE (a .csv, .json, "
    ".parquet — a link that downloads). It fetches it, VERIFIES it parses into rows before "
    "accepting it, and attaches it with its citation. run_python cannot: the sandbox has "
    "no network, so a pandas.read_csv of a URL fails there",
    "  open_page(url)                — YOU KNOW THE PUBLISHER, NOT THE FILE. It reads the "
    "page's own HTML table and shows you the rows that are on it, downloading nothing "
    "else. This is the door when a statistics agency has the number on a page and you "
    "cannot see a download link",
    "  read_document(path)           — THE MATERIAL IS ALREADY HERE and is not rows: a "
    "PDF, a scan, a DOCX, an XLSX. It reports per page whether the text came from a text "
    "layer or from OCR, and the confidence. That provenance is the reason not to reach for "
    "a parser in run_python, which would hand you a number with no indication it might be "
    "an OCR misread. A data dictionary is usually one of these, and it is what tells you "
    "what a column MEANS — which is the half `screen_leakage` cannot see",
    "  fetch_api(url)                — GET one https URL the USER gave you and store the "
    "response with its provenance (url, fetch time, sha256, the licence the platform "
    "declared). It stores bytes; it does not parse them, so profile the file before citing "
    "anything. A URL you remembered rather than were given is a guess: ask for it. An "
    "authenticated endpoint belongs in a pipeline SOURCE NODE, where the key is a "
    "${NAME} reference the run resolves — you never see a key. THE RIGHT CHOICE the "
    "moment this workspace holds a credential: the platform behind that name is already "
    "reachable and needs nothing further from the user",
    # The warning is `acquire.SNIPPET_NOTE` itself, not a paraphrase of it. The
    # observation this loop builds already reads the constant, so a hand-copied
    # third wording here is the version that goes stale — and the one the model
    # is trained on by the system prompt.
    "  web_search(query)             — ask a search engine a QUESTION (a method, a "
    "definition, a paper, a regulator's guidance) and get back titles, urls and snippets. "
    + _SNIPPET_NOTE +
    " An empty result list means the index had nothing, which is a fact "
    "about the index and not about the world",
    "  read_page(url)                — read one https page or PDF and get its TEXT, its "
    "provenance (url, fetch time, sha256, the licence the publisher declared) and its DOI "
    "or arXiv id when it carries one. A PDF is read by its text layer where it has one and "
    "by OCR where it does not, and the confidence comes back with it. A page that could "
    "not be read says WHICH — a 404, a login wall, a CHALLENGE SCREEN, a scan with no OCR "
    "and an empty body are five different facts and none of them is 'the page says "
    "nothing'; and text off a JS page that no browser rendered says so in `how` and in "
    "`problem`, so treat it as the shell it is. What comes back is "
    "what the page SAYS; that is not the same as what is TRUE, and a page is not evidence "
    "for a number. Use it to learn a method, then MEASURE over the user's own rows",
    # It had no line at all — offered in the enum, described nowhere, which is
    # the condition the twelve zero-call tools were all in.
    "  knowledge_context()           — recall the external claims THIS workspace has "
    "already had checked, each with how many INDEPENDENT sources carry it and when that "
    "was last confirmed. Cheaper and more honest than re-searching: an unchecked, "
    "contradicted or stale claim is withheld rather than returned, so what comes back is "
    "the admissible set. It is still what somebody WROTE, not a measurement — it grounds "
    "nothing and it is a lead to go and test on the user's rows",
    "  publish_signal(slug, value_key, path)  — publish a figure from a file you produced "
    "as the next VERSION of a signal the user already declared. Never invent a slug: if "
    "the workspace has none, say so and let the user declare one. THE RIGHT CHOICE when a "
    "number you measured is one the user tracks OVER TIME: published, it gets a version, a "
    "history and a lineage back to what produced it, so next month's value is comparable "
    "with this one. A figure that only appears in your written answer has none of that and "
    "cannot be recomputed",
    "  design_pipeline(action, ...)  — build a pipeline WITH the user, one node at a "
    "time: action=add_node(kind, title, capability, first, needs, credentials) | connect | "
    "relate | record_verdict | remove_node | set_objective | promote | show | credentials. "
    "Every call returns the pipeline read back, so say what it now IS. A node kind is a "
    "CONTRACT: source brings data in, shape reshapes, measure measures, relate adjudicates "
    "a stated relationship, model trains, signal publishes. A relationship the user states "
    "is UNTESTED and must not be used as a predictor until test_precedence has said whether "
    "it LEADS the target or merely TRACKS it — those are different answers and only one "
    "supports a forecast. A node references a credential by NAME; never put a key in a node. "
    "THE RIGHT CHOICE when the answer has to happen AGAIN — next month, on next month's "
    "file, unattended. A pipeline holds no absolute paths, so it rebinds to a new dataset; "
    "an analysis written in run_python is a one-off that nobody can re-run without you",
    "  search_files(regex, glob)     — regex-search file CONTENTS across the workspace, "
    "returning path + line number per hit. Use this to FIND the file that has the column "
    "or value you need; do not read_file your way through a directory to look for it, and "
    "do not write a glob-and-grep loop in run_python — this one already returns the line "
    "number and stays inside the workspace boundary",
    "  screen_leakage(path, target)  — quarantine target proxies",
    # WHEN to reach for it leads, because a tool the model never picks is a
    # description problem before it is a capability problem: twelve tools had
    # been offered on every turn of every run and called zero times. The second
    # sentence is the one that has to do the work here, because `rank_signals`
    # is the neighbour that absorbs this one's traffic — it needs a target, and
    # the whole point of this tool is the case where nobody knows the target
    # yet. `discover.py` proposes next questions from findings and ranked
    # signals alone; the map is what gives it pairs to propose about.
    # ITS OWN LIST ELEMENT. `_tool_catalogue` splits SYSTEM_RULES by element,
    # and adjacent string literals concatenate — written into the group below
    # this one, `query_graph` swallowed `map_relationships` entirely and that
    # tool vanished from the catalogue the compressed prompt is built from.
    # SHORT ON PURPOSE. Every tier this returns explains itself on the edge it
    # returns it on, so the spec does not repeat the ranking semantics — it
    # says what the tool is for and gets out of the way. The preamble is a
    # per-call cost on every turn of every run; see ALPHA_RUN_CEILING.
    # `(target|column|why)`, and `_property_owners` splits a signature on
    # COMMAS — so this read as ONE argument named "target|column|why" and the
    # three real ones were owned by nobody. Written with commas now, and
    # `column` dropped because it was never declared in ACTION_SCHEMA either.
    "  query_graph(target, why) — WHAT THIS PROJECT ALREADY MEASURED, across runs. "
    "target=X: what bears on X and how good the evidence is. column=Y: what moves with Y. "
    "why=\"a sentence\": the chain from what the user asked to that claim. No arguments: "
    "what is still open. CHECK IT BEFORE map_relationships — the pair may already be "
    "measured. Context, not evidence: re-measure anything you will report.",
    # ITS OWN LIST ELEMENT, like every other tool here: `_tool_catalogue`
    # splits SYSTEM_RULES by element and adjacent string literals concatenate,
    # so a block written into the one above it is swallowed and the tool
    # vanishes from the catalogue the compressed prompt is built from. That has
    # already happened once, to `map_relationships`, which is the next element.
    # SHORT ON PURPOSE, and the trim is a measurement rather than a style
    # choice: the alpha preamble had 241 tokens of headroom under
    # ALPHA_RUN_CEILING before this tool existed, and a full specification is
    # paid on every dataset turn of every run. What stays is WHEN to reach for
    # it and the anti-pattern it exists to stop; the argument semantics are in
    # the wire schema, which the same call already carries, and the rest is in
    # `run_graph.py` where a reader who needs it will be.
    "  artifact(path, version, output_path) — WHAT THIS FILE USED TO BE, AND HOW TO GET IT "
    "BACK. `path` alone lists every content that path has held, oldest first, each with "
    "its sha256, the step that wrote it, and whether the bytes there now are ones a run "
    "recorded. Add `version` to write those bytes back. NEVER COPY A FILE BEFORE "
    "OVERWRITING IT: every version is already kept, so the earlier one is one call away. "
    "Grounds nothing — a hash is provenance, not a measurement.",
    "  map_relationships(path)       — MAP THE FILE: what moves with what, which of those "
    "survive a third column being held fixed, and which VANISH when it is. THE SECOND STEP "
    "AFTER profile_dataset whenever the question is open — 'what is in here', 'what should "
    "I look at', 'what affects X' — because it answers from the rows rather than from a "
    "guess at which column to rank against; rank_signals needs a target and ranks one "
    "column against it, this needs none and measures every usable pair. It carries n per "
    "pair and refuses to rank a strength measured on too few rows, and it NAMES the pairs "
    "its budget left out rather than presenting a truncated map as a complete one. A pair "
    "that vanishes under conditioning is the single entry a correlation matrix gets wrong. "
    "It GROUNDS — the harness computed it — and it draws no arrows: a direction comes only "
    "from a clock in the rows or from the user asserting one, never from strength, so "
    "report these as 'move together', never as 'drives'",
    # DERIVED FROM `OP_NAMES`, not typed again. This was sixteen ops written
    # out by hand a few lines below the import of the real set, and the
    # seventeenth went into the enum, the schema and the dispatch while this
    # line still advertised sixteen -- so `match_rules` existed, worked, and no
    # model could know it was there. `derive` stays FIRST for the reason the
    # comment below gives; the rest follow in `OP_NAMES` order.
    "  transform_data(path, ops, output_path)  — "
    + "/".join(["derive"] + [o for o in _TRANSFORM_OPS if o != "derive"])
    + ". "
    # `derive` named FIRST and with the example spelled out, because a
    # capability the prompt does not name is a capability that is never called
    # -- measured: 12 of 26 tools at zero calls across 183 steps. It is also the
    # op whose absence cost the most: seven consecutive run_python steps in one
    # run, computing a rate that then could not be cited.
    "IF THE FILE HAS A DESIGN WEIGHT, USE IT: "
    "{\"op\":\"aggregate\",\"by\":[\"wave\"],\"agg\":{\"score\":\"mean\"},"
    "\"weights\":\"weight\"} makes every mean a WEIGHTED mean and returns `effective_n` "
    "beside it. An unweighted mean over a weighted sample describes the respondents, not "
    "the population, and is the wrong number however carefully it is computed. "
    "DERIVE IS HOW YOU COMPUTE A RATE: {\"op\":\"derive\",\"name\":\"cases_per_100k\","
    "\"expression\":\"cases_reported / population * 100000\"} adds a real column, and any "
    "rate, ratio, share, difference or percent change goes here. "
    # The whole-frame aggregate had no line anywhere in this catalogue, so the
    # one route from a computed quantity to a citable one existed and was
    # undiscoverable. See the HARD CONSTRAINTS entry and DABstep 1273.
    "AND AGGREGATE WITH NO `by` IS HOW THAT BECOMES A FIGURE YOU CAN QUOTE: "
    "{\"op\":\"aggregate\",\"agg\":{\"cases_per_100k\":\"mean\"}} is ONE figure over "
    "every row that reached that step, and it comes back in the result rather than only "
    "in the file — derive then aggregate is the entire route from 'the answer is "
    "something I have to compute' to a grounded number, with no script in it. "
    "THE RIGHT CHOICE for "
    "every clean, reshape and computed column, for one reason: this tool GROUNDS and "
    "run_python does not, so a figure derived here can be ranked, tested and quoted while "
    "the same division in a script cannot be cited at all. Each op is also RECORDED with "
    "the row and column counts either side of it, so the result replays against next "
    "month's file and a reader can tell a dedupe from a filter that dropped a third of "
    "the rows",
    "  train_model(path, target)     — cross-validated tournament vs a dummy baseline; "
    "persists the winner so it can score new data",
    # The catalogue is `subagent.SPECS` read out loud. A hand-written second
    # description here is the one that goes stale, and it is the one the model
    # is trained on.
    "  delegate(subagent, objective, also)  — hand a self-contained JOB to a subagent that runs "
    "in its own context and returns a summary. Use it when the work would otherwise flood "
    "this conversation with material you do not need to keep (papers, every column of a "
    "wide file), or to grade something you produced — you are not a reliable judge of your "
    "own finding. It costs several times a tool call, so delegate a job, not a question. "
    "The subagent sees none of this conversation: state the whole task. Its summary "
    "grounds nothing — to cite a number, measure it here. `also` runs further subagents "
    "CONCURRENTLY with the first, for jobs that do not depend on each other: three "
    "independent hypotheses screened at once cost one step, not three.",
    # THE SHORT FORM, because this is now paid for on every call. `delegate`
    # moved into `_ALWAYS_REACHABLE`, and the full 607-char catalogue there
    # pushed the preamble past the compression budget. The names and what each
    # is FOR are what the prompt must carry; the reasoning behind each stays in
    # `subagent.py`. Still DERIVED from SPECS, so the prompt cannot advertise a
    # subagent that does not exist.
    _subagent.catalogue(short=True),
    "  finish(answer, unanswerable)  — the answer, and the end of the run. Set "
    "unanswerable=true when the data CANNOT answer the question — a column that "
    "does not exist, a period not covered, a premise the data does not contain. "
    "Say what is missing in `answer`. That is a complete outcome, not a failure, "
    "and it is better than spending the rest of the budget looking for something "
    "you have already established is not there",
    # `summarise` had NO line here at all while sitting in the tool enum on every
    # turn: 26 offers, one of them undescribed. It is an exact alias — `_execute`
    # rewrites it to `finish` — and it exists only because `planner.PLANNABLE`
    # names the final step "summarise", so it cannot simply be deleted from the
    # enum without breaking `test_tool_contract`. Saying what it is beats
    # offering it blank; the real fix is to rename the planner's action, which is
    # a change in a file this one does not own.
    # SHORT, because a workspace holding a paper pays for this on every call.
    # The reasoning behind each verdict lives in `reproduce.py`, which is where
    # a reader who needs it will be; the prompt carries what the model must do.
    # Same trade `delegate` made when it became reachable, and the ceiling in
    # `test_prompt_compression` is NOT moved for it.
    "  reproduce(claims, results, values_path) — CHECK A PAPER AGAINST ITS OWN METHOD. Register "
    "each figure it states — value, the paper's procedure for it, the tolerance its "
    "precision allows — BEFORE computing; then submit what that procedure gave. THE "
    "HARNESS decides each verdict, so a figure reached by a route the paper never "
    "states is `underspecified` however well it matches. What cannot run here is "
    "`infeasible` with the reason; the authors' own published weights evaluated "
    "instead are `artifact_confirmed`. Submit the figures as values_path=<file> "
    "rather than inline: only that form survives into a re-runnable pipeline, "
    "because a replay must re-read what it just computed",
    "  summarise(answer)             — the same thing as finish(answer), under the name "
    "the plan uses for its last step. There is no reason to prefer it: call finish",
    # THE SIGNATURE IS WHAT GIVES THIS TOOL ITS PROPERTIES. `_property_owners`
    # parses this line, so `cites`/`unanswered_slots`/`caveats` belong to this
    # tool and to no other, and `_as_union` puts them on this branch alone. A
    # tool declared in the enum with no line here owns nothing and falls into
    # the `design_pipeline` catch-all, which is how a property comes to ride on
    # a branch that cannot use it.
    "  finish_with_claims(answer, cites, unanswered_slots) — finish, saying which figure "
    "answers what. Each cite is {slot, ref, value}: the quantity, the step marker of the "
    "observation it came from, and the figure as you wrote it. The harness re-reads that "
    "observation and checks it carries the value, so a figure attached to the wrong "
    "measurement is caught. unanswered_slots names what you did not answer",
    "",
    "USE transform_data FOR CLEANING AND RESHAPING, not hand-written pandas. It records "
    "what it did and — unlike a script — it can be re-run next month against a different "
    "file. run_python is for analysis it cannot express, not for a dedupe.",
    "USE train_model rather than writing sklearn by hand. Hand-written training prints "
    "numbers and persists nothing: no estimator, no baseline, no corrected standard error, "
    "and nothing that can score next month's file.",
    "",
    "STATE BETWEEN STEPS",
    "Each run_python is a FRESH interpreter — a variable from step 3 does not exist in "
    "step 7. Inside run_python you have save_state(name, obj), load_state(name), "
    "has_state(name) and list_state(): put an intermediate frame there and load it later "
    "instead of re-deriving the whole chain from the raw file in every script. Your "
    "working directory is the project workspace, so a file you wrote with write_file "
    "opens at its plain relative path.",
]


#: WHETHER THE STRICTER FINISH DOOR IS DECLARED AT ALL, and it is OFF by
#: default for a measured reason rather than a cautious one.
#:
#: MEASURED on the alpha fixture (`test_prompt_compression.alpha_reachable`,
#: one real CSV, the affordance block the loop actually builds):
#:
#:     baseline                                   9,244   ceiling 9,280
#:     declared, NOT offered this turn            9,338   (+94)
#:     declared and offered                       9,483   (+239)
#:
#: Headroom is 36 tokens. **It does not fit, and the ceiling is not moved for
#: it.** The +94 is the part `reachable_tools` cannot narrow away: an enum
#: member, two property keys in the flat schema, the same two on `_as_union`'s
#: catch-all branch, and the one-line TOOLS headline every declared tool gets.
#: A tool the model may NAME is a tool whose contract it has been SHOWN, and
#: that is the right rule -- it is simply not free.
#:
#: So "a tool only some profiles offer" is made true at the SCHEMA, which is
#: the only place it can be true. Off: this module is byte-identical to the
#: day before, `preamble_tokens` returns 9,244, and every ceiling assertion in
#: the suite holds. On: the door exists and every binding it declares is
#: validated and persisted.
#:
#: THE POINT OF THE SWITCH IS THE MEASUREMENT, not the caution. Nothing here
#: can say how often a declared binding is VALID, and the standing discipline
#: on this project is that a rate comes before a gate -- 2-3 memorable failures
#: is the measured noise floor. Turn it on, collect `LoopResult.bindings`,
#: report the rate, and then argue about the 94 tokens with a number in hand.
OFFER_FINISH_WITH_CLAIMS = (
    os.environ.get("LABRYNN_FINISH_WITH_CLAIMS", "").strip().lower()
    in ("1", "true", "yes", "on")
)

#: The declaration, withdrawn in ONE place when the switch is off.
#:
#: Both halves together, because they are one fact. `_tool_catalogue` keys the
#: TOOLS block off the enum and files a line whose head is not a known tool
#: under the tool ABOVE it -- so removing the enum member alone would have
#: silently handed `finish_with_claims`'s headline to `summarise`, and the
#: prompt would advertise the door while the schema refused it.
#:
#: Placed here, after SYSTEM_RULES and before `_TOOLS_START`, `_tool_catalogue`
#: and `_property_owners`, all of which read these two structures.
if not OFFER_FINISH_WITH_CLAIMS:
    ACTION_SCHEMA["properties"]["tool"]["enum"].remove("finish_with_claims")
    for _prop in ("cites", "unanswered_slots"):
        ACTION_SCHEMA["properties"].pop(_prop, None)
    SYSTEM_RULES = [
        line for line in SYSTEM_RULES if "finish_with_claims(" not in line
    ]
    # AND THE HAND-KEPT TABLE, which `test_engine_discovery` cross-checks
    # against the enum and caught within the hour: an argument contract for a
    # tool the schema does not declare is a promise about a door that is not
    # there. `REQUIRED_ARGS` is defined below, so the withdrawal is completed
    # where the table is -- see the line after it.


# ======================================================================
# PREAMBLE COMPRESSION
# ======================================================================
# MEASURED on an alpha run of 28 professional tasks against the live backend:
# SYSTEM_RULES is 17,741 chars (~4,435 tokens) and the wire form of
# ACTION_SCHEMA is 8,234 chars (~2,058 tokens). That ~6,493-token preamble is
# re-sent on every single call — 18 calls x 6,493 = ~117,000 tokens, 57% of the
# 200k run ceiling — and 46.9% of SYSTEM_RULES is the full specification of
# tools that had been called ZERO times across 183 recorded steps. History, by
# contrast, was 9,360 chars for six steps. The context is not the problem; the
# static preamble is.
#
# The fix is NOT a shorter hand-written prompt — that is a second copy of the
# tool descriptions and it is the one that goes stale (`subagent.tool_prompt`
# and `test_affordances` both read the block below as the authority). It is to
# DERIVE what goes in this turn's prompt from the one catalogue: full
# specification for a tool this workspace can use right now, one line for the
# rest, and no prose in the wire schema that the specification already carries.

#: Tools with NO precondition. They work on an empty workspace, on turn 1, on
#: every turn, so their full specification is always worth its tokens.
#:
#: `delegate` IS ONE OF THEM, and its absence here was a defect rather than a
#: judgement. It is in no dataset set either and no affordance names it, so the
#: 803-line subagent engine was unreachable from the model on every turn of
#: every run -- three subagents that could never be called. The refusal branch
#: in `_execute` carries `subagent.catalogue()` in its error text for exactly
#: that reason, which is a workaround for a tool that is never in context, and
#: it only fires once the model has somehow guessed the tool exists.
#:
#: The cost is real and is accepted: the catalogue is ~600 chars on every call
#: rather than a headline. A capability the model cannot see costs its whole
#: implementation instead, which is the worse bill.
_ALWAYS_REACHABLE = frozenset({"run_python", "read_file", "write_file", "finish", "delegate"})

#: THE FINISH DOOR'S OTHER NAMES, rewritten to `finish` before any gate runs.
#:
#: `summarise` because `planner.PLANNABLE` calls the last step that, and a
#: plannable action with no handler was silently SKIPPED. `finish_with_claims`
#: because it is the same door with the binding declared.
#:
#: DERIVED FROM THE ENUM, and that is the load-bearing part rather than tidiness.
#: A door the schema withdrew must not be walkable by a model that names it
#: anyway, and `test_engine_discovery` cross-checks the dispatch branches
#: against the enum in BOTH directions -- a `tool == "finish_with_claims"`
#: literal would be a branch on a name the schema does not declare whenever the
#: switch is off, which is the dead-route defect that check exists to catch.
#: One tuple, filtered once, and the two tables cannot disagree in either state.
_FINISH_ALIASES = tuple(
    t for t in ("summarise", "finish_with_claims")
    if t in ACTION_SCHEMA["properties"]["tool"]["enum"]
)

#: The measurement spine: tools that need rows in front of them, and that a
#: dataset alone makes actionable. Fully specified only when this run actually
#: has one — a spec for a tool that would have nothing to run on is the
#: clearest case of the 46.9% above.
#:
#: `test_precedence` is deliberately NOT here even though it takes a dataset:
#: it needs rows with a CLOCK in them, and `affordances._ordering` measures
#: exactly that off the stored profile. Granting it a full spec for any dataset
#: would be this module guessing at a precondition another module measures.
#: `transform_data` is not here either — every dataset can be reshaped, so
#: "reachable" is trivially true for it and buys nothing, and its 657-char
#: specification was in the measured 46.9%. Both keep their one-line form and
#: both get their full form the moment an affordance says they are the move.
#: `map_relationships` is here for the same reason `rank_signals` is: rows are
#: its only precondition, it needs no target and no stored profile, and no
#: reading of the workspace turns it on — so no `Offer` names it and this list
#: is the only place that can. It was registered in six name sets and left out
#: of this one, which meant every dataset turn shipped its 978-char
#: specification compressed to a 121-char headline UNDER `_ONE_LINE_NOTE` —
#: "this workspace cannot use them right now" — on exactly the turns the tool
#: applies. House rule 6 in the direction the note's own docstring warns about.
_DATASET_REACHABLE = frozenset({
    "profile_dataset", "rank_signals", "record_hypothesis", "test_hypothesis",
    "screen_leakage", "train_model", "map_relationships", "inspect_rows",
    # Rows are not even its precondition — it reads what the project already
    # measured — but it is only useful once a dataset exists, and leaving it
    # out would compress its specification to a headline on exactly the turns
    # it applies. That is the defect this set's own docstring describes.
    "query_graph",
    # ROWS ARE NOT ITS PRECONDITION EITHER -- it reads the run graph, which
    # SQLite holds across runs -- but a dataset is the measured proxy for "this
    # project has files under it", which is the state in which a version
    # history can be non-empty. No affordance names it and none should: the
    # affordance block reports what is TRUE of the workspace now, and "an
    # earlier version of something may be wanted" is a property of the next
    # turn, not of the last one. Leaving it out of every set is the `read_page`
    # state -- in the enum, compressed to a headline on every turn of every
    # run -- which the audit reports as "in no reachable set" and which this
    # codebase has now paid for three times.
    "artifact",
    # `transform_data` WAS MISSING, and the cost was measured.
    #
    # No `Offer` in `affordances` has ever named it, and it was not here
    # either, so its full specification was compressed to a one-line headline
    # on EVERY turn of EVERY run — including every run that had a dataset
    # loaded, which is the only situation in which it can be used at all.
    #
    # It is the grounding tool for cleaning and reshaping. Hidden, the agent
    # did the same work in `run_python`, whose output does not ground: measured
    # across nine alpha runs, `run_python` took 27% of all steps and failed 21%
    # of the time, while `transform_data` was called ONCE in 70 steps and that
    # call failed. One run spent seven consecutive `run_python` steps computing
    # a rate and then reported it could not be determined.
    #
    # Having a dataset IS the precondition for transforming it, exactly as it is
    # for profiling it. There is no further state to check, which is why
    # `affordances` has nothing to say about it and why it belongs here.
    "transform_data",
})

#: Cap for BOTH derived short forms — a tool's one-liner and a schema
#: property's description. One constant because they are one decision: how much
#: of a sentence is enough to know what a thing is when you are not being asked
#: to use it this turn.
_ONE_LINE_CHARS = 120

#: How much of a one-liner has to be DESCRIPTION rather than signature. A
#: quarter of the line, derived from the cap above rather than chosen beside
#: it: below that the short form says only what the signature in the wire
#: schema already says, and the tool is offered with nothing to go on.
_MIN_DESCRIPTION_CHARS = _ONE_LINE_CHARS // 4

#: Properties that describe the SHAPE OF A TURN rather than one tool, so no
#: tool's specification carries them and they keep their description in the
#: wire schema whatever is reachable.
_TURN_PROPERTIES = frozenset({"thought", "tool", "answer"})


#: String arguments where EMPTY IS A VALUE, so they may not be length-gated
#: below. Both are deletions rather than omissions: `new_string: ""` is how
#: `edit_file` removes a passage, and `content: ""` is how `write_file` makes an
#: empty file. Two entries, each because empty MEANS something there -- not
#: because the check is inconvenient.
_EMPTY_IS_A_VALUE = frozenset({"content", "new_string"})


def _forbid_empty_strings(schema: dict[str, Any]) -> None:
    """A string argument may not arrive empty. Declared, so the model is asked.

    `meaningful_args` ALREADY treats `""` as not-supplied -- it is how the
    harness reads a key the model filled with nothing. The schema said the
    opposite: `{"type": "string"}` accepts `""`, and `required` is satisfied by
    it. So the model could send a value the harness would then discard, and
    nothing anywhere objected.

    MEASURED, BLADE `reading` on gpt-oss-20b, the 25-step run that grounded one
    thing. EVERY step carried `thought: ""` -- twenty-five actions, not one
    line of reasoning -- alongside junk keys (`value_key`, `url`, `verdict`)
    belonging to no tool in the call. Twelve of them were byte-identical
    `list_files` calls that SUCCEEDED, so no failure guard fired and the
    attempt ledger's warning was simply ignored. The run spent 337,035 tokens
    and 24 calls to profile one file.

    `thought` is required on every branch INCLUDING the catch-all, so gating it
    catches a degenerate action whatever tool it names -- which is why this is
    one rule rather than a check per tool.

    WHY THIS WORKS NOW AND WOULD NOT HAVE BEFORE: a violation returns a
    validation error, and `client._with_repair_turn` fires only on a non-empty
    error list. Until `validate` learned `anyOf` the action schema produced no
    errors at all, so declaring this would have changed nothing. The repair
    costs a CALL and no step, which is the trade this whole file keeps making.

    APPLIED TO THE COMPRESSED UNION, NOT TO `ACTION_SCHEMA`. `minLength` is in
    `capabilities._NON_PORTABLE_KEYS` -- OpenAI strict mode rejects it -- and
    `ACTION_SCHEMA` is checked against that portable subset by
    `test_the_schema_stays_portable`. The union is already outside the subset
    by construction (`anyOf` is on the same list), so the constraint rides
    where non-portable constraints already ride, and the flat schema every
    provider sees stays inside it.

    That is this codebase's existing rule, not a new one: "we register only
    what all of them accept and enforce the dropped bounds in Python, where we
    control the executor" -- `capabilities`, above `_NON_PORTABLE_KEYS`. Python
    is `schema.validate`, which implements `minLength` already.

    SCOPED TO THE TURN'S OWN FIELDS, and the scope is the whole argument. For a
    tool ARGUMENT, empty and absent mean the same thing and `meaningful_args`
    already collapses them -- `{"value_key": ""}` cost the measured run nothing,
    it was dropped before dispatch. What cost it everything was `thought: ""`:
    an action with no reasoning behind it, which is not "an argument I am not
    using" but "I did not think". Same for `answer`, where empty is a finish
    that finished nothing.

    Gating every string instead was tried and priced: it put the per-call
    preamble at 8,870 tokens against a ceiling of 8,640, because `minLength`
    rides once per property PER BRANCH. Two properties cost almost nothing and
    catch the entire measured failure; thirty-seven cost 230 tokens a call to
    restate a rule the harness already applies.
    """
    for name in ("thought", "answer"):
        spec = schema.get("properties", {}).get(name)
        if spec and spec.get("type") == "string" and name not in _EMPTY_IS_A_VALUE:
            spec.setdefault("minLength", 1)

_TOOLS_START = SYSTEM_RULES.index("TOOLS") + 1
#: The TOOLS block ends at its first blank line, which is the same boundary
#: `subagent.tool_prompt` breaks on. One definition, so a line added to the
#: block cannot be inside it for one reader and outside it for the other.
_TOOLS_END = next(
    (i for i in range(_TOOLS_START, len(SYSTEM_RULES)) if not SYSTEM_RULES[i]),
    len(SYSTEM_RULES),
)

#: A sentence boundary, and NOT the full stop inside "e.g." or "i.e.".
#:
#: It was `(?<=[.?!;])\s` alone, so the abbreviation ended the sentence and
#: `_clip` handed the model a description terminating in "— e.g." with the
#: example cut off. Five properties carry one, `falsifiers` among them: its
#: whole job is to show the {statistic, comparator, threshold} shape by example,
#: and the example was exactly the part removed. A dangling "e.g." is worse than
#: no example -- it says one is coming and then does not arrive.
_SENTENCE_END = re.compile(r"(?<![eE]\.g\.)(?<![iI]\.e\.)(?<=[.?!;])\s")
_SIGNATURE = re.compile(r"^\s*([a-z_]+)\(([^)]*)\)")


def _tool_catalogue() -> list[tuple[str, list[str]]]:
    """The TOOLS block parsed into (tool name, the lines describing it).

    PARSED, not kept as a parallel dict. SYSTEM_RULES is the authority — the
    subagents' prompts are filtered out of it and `test_affordances` joins the
    acquisition doors to it — and a second structure here would be the copy
    that drifts, and the one this loop is trained on.

    A line whose first token is not a tool name belongs to the tool above it.
    That is how `_subagent.catalogue()` stays attached to `delegate` and is
    dropped with it: 607 chars of subagent descriptions is not something to
    send to a model that is not being offered `delegate` in full.
    """
    names = set(ACTION_SCHEMA["properties"]["tool"]["enum"])
    out: list[tuple[str, list[str]]] = []
    for line in SYSTEM_RULES[_TOOLS_START:_TOOLS_END]:
        head = line.strip().split("(")[0].split(" ")[0].strip()
        if head in names:
            out.append((head, [line]))
        elif out:
            out[-1][1].append(line)
    return out


TOOL_CATALOGUE: list[tuple[str, list[str]]] = _tool_catalogue()


def _clip(text: str) -> str:
    """First sentence, capped. The ONE way a short form is derived here.

    Truncation, never a rewrite: a hand-written short form is a second copy,
    and it is the one that goes stale and the one the model is trained on. Cut
    on a word boundary, because a description ending mid-word reads as a bug
    and gets acted on as one.
    """
    first = _SENTENCE_END.split(" ".join(text.split()), 1)[0]
    if len(first) <= _ONE_LINE_CHARS:
        return first
    clipped = first[:_ONE_LINE_CHARS]
    word = clipped.rsplit(" ", 1)[0]
    # …but the word boundary must still leave a DESCRIPTION behind.
    # `transform_data`'s first sentence is its signature followed by one
    # space-free 100-char token (join/pivot/resample/…), so the rsplit backed up
    # to `transform_data(path, ops, output_path) -` — one character of
    # description — while SYSTEM_RULES, which compression never touches, still
    # orders the agent to use it for cleaning and reshaping. A tool ordered with
    # no argument information in the prompt is either ignored (back to
    # hand-written pandas, the thing that rule exists to stop) or costs a call
    # to the InvalidArguments example. Cutting mid-token is the lesser evil: the
    # ellipsis already says the line was cut.
    signature = _SIGNATURE.match(clipped)
    described = len(word) - (signature.end() if signature else 0)
    return (word if described >= _MIN_DESCRIPTION_CHARS else clipped) + " …"


def _headline(line: str) -> str:
    """A tool's one-liner: what it is, without its case law."""
    return "  " + _clip(line)


def specification_of(tool: str) -> str:
    """A compressed tool's FULL specification, for the reply its headline promises.

    `_ONE_LINE_NOTE` tells the model, on every turn that compresses anything:
    "Call one anyway and the harness replies with exactly the arguments it
    wants." THE HARNESS DID NOT DO THAT. It replied with whichever single
    argument its first guard happened to miss --

        read_page  -> "read_page needs 'url'."
        edit_file  -> "WorkspacePathError: path is required"

    -- so the model fixed that one argument, was refused for the next, and paid
    a step per argument. It never received the CASE LAW it was promised.

    WHAT IT WAS NOT MISSING WAS THE SIGNATURE, and this docstring used to say
    otherwise. `_clip` keeps a block's FIRST SENTENCE and every one of the 30
    blocks opens with its signature, so the compressed headline already reads
    `edit_file(path, old_string, new_string)`. MEASURED: it was on screen for
    every step of the run that "never learnt those arguments". So the claim was
    wrong about what the model could see, and the fix is not to print the
    signature twice. What a headline cannot carry is the conditions, the
    refusals and the worked shape of a call — which is what a FAILED call needs
    and what this returns.

    MEASURED, BLADE `reading` on gpt-oss-20b. `read_page`, `reproduce`,
    `edit_file` and `list_files` are all compressed on a dataset turn, and
    across runs 3-8 EVERY failed step was a call to one of them.

    The specification already exists -- `TOOL_CATALOGUE` is parsed from the
    same SYSTEM_RULES the expanded block is rendered from -- so this hands back
    what the prompt would have shown had the tool not been compressed. Nothing
    is authored here, which is why it cannot drift from what an uncompressed
    turn says.

    WHY IT IS STILL SENT ON FAILURE AND NOT PRE-EMPTIVELY. Pre-expanding the
    four tools behind those failures was priced at +431 tokens on EVERY call
    against a 10k-token step, breaking even at 0.25 saved steps per run — a bet
    that pays only if the missing signature is what caused the failures. It was
    on screen. Spending that on every turn to re-show what is already shown, and
    to hand full case law to the 47% of compressed calls that never fail, buys
    nothing that this does not; sent HERE it costs only the turns that actually
    went wrong.
    """
    for name, block in TOOL_CATALOGUE:
        if name == tool:
            return "\n".join(str(line) for line in block).rstrip()
    return ""


#: Said once, under the compressed block. Without it a one-line tool reads as a
#: tool that does not exist, and house rule 6 runs the other way too: a control
#: that WILL work must not present itself as one that will not.
#: IT SAID THE ARGUMENTS WERE NOT THERE. They are: `_clip` keeps a block's first
#: sentence and every block opens with its signature, so a one-line tool reads
#: `edit_file(path, old_string, new_string)`. Telling the model those arguments
#: "are not worth your context" over a line that names them taught it to
#: distrust the line it was reading. What the line genuinely omits is the case
#: law, so that is what the note now claims — and `specification_of` is what
#: supplies it, on the first failed call rather than on every turn.
#: AND IT STOPPED INVITING A FREE PROBE. "Call one anyway and the harness
#: replies with the full specification" reads as an offer to spend a step
#: discovering arguments the line already names, and the schema is what enforces
#: them now (see `_ALWAYS_PRECISE`). Saying it shorter is also what pays for
#: that: −46 tokens here against the branch's +39, on 56 of slack.
_ONE_LINE_NOTE = (
    "  (One-line tools are callable — the line IS the signature, so send those "
    "arguments. It omits only when to use one; the harness supplies that if a "
    "call fails.)"
)


#: How many completed steps a run may spend WITHOUT observing anything before
#: the offered tool set narrows to the ones that can ground.
#:
#: MEASURED over 62 benchmark runs. First successful grounding step across the
#: 49 runs that grounded at all: step 0 → 27 runs, step 1 → 14, step 2 → 6,
#: step 3 → 1, step 8 → 1. No FINISHED run first grounded later than step 2, so
#: at 3 the gate touches six runs and all six are already failures — zero
#: finished runs are affected, four zero-grounding runs are rescued, and ~1.12M
#: tokens (7.6% of the corpus) stop being spent on nothing.
#:
#: The failure it exists for has one shape: a `read_file` monoculture. Eight
#: real runs called nothing but `read_file`/`search_files` and paged a data file
#: through the context window by hand — run 1829 read 0.6% of a 23.5 MB CSV in
#: 28.6 KB slices, because `observation_cap(window_tokens)` is 28,600 chars and
#: six of those slices exactly saturate the history window, which is then
#: re-sent every turn. It spent 558,638 tokens and answered nothing.
#: `profile_dataset` on the same file returns ~700 chars and GROUNDS.
#:
#: Every one of those runs was diagnosable at step 1: `ledger.has_grounding` is
#: available on every turn and was read only at the finish door, where
#: `_empty_handed` writes the diagnosis into the failure message it could have
#: acted on five steps earlier.
_GROUND_BY = 3

#: How many times the gate may refuse consecutively before the run is stopped.
#: Two tries to switch tools; the third refusal says the model is not going to.
MAX_GROUND_REFUSALS = 2

#: The grounding tools that measure something ALREADY HERE, as opposed to the
#: ones that go and fetch it. DERIVED from the evidence kind, never enumerated:
#: `_EXTERNAL_SOURCE_KIND` is exactly the label `_GROUNDING_TOOLS` puts on
#: material the harness fetched, so a tool added to either set lands on the
#: right side of this without a second list to keep in step.
#:
#: THE DISTINCTION IS WHAT MAKES THE GATE'S GUARD HONEST. The guard asks "is
#: there something here to ground WITH", and `fetch_source` is not an answer to
#: that — it is an offer to go looking, which an empty workspace always carries
#: ("there is no dataset here, acquisition is the only move"). Counting it made
#: the gate fire on a run that had nothing at all, took away its only exit, and
#: turned an honest "Not Applicable" into a `model_unavailable`. Measured on
#: `test_ungrounded_floor`, which is the test that pins that exit.
_LOCAL_GROUNDING = frozenset(
    t for t, kind in _GROUNDING_TOOLS.items() if kind is not _EXTERNAL_SOURCE_KIND
)


def reachable_tools(
    tools: Iterable[str],
    *,
    dataset_path: Optional[str] = None,
    affordance_block: str = "",
    objective: Optional[str] = None,
) -> set[str]:
    """Which of `tools` this workspace can actually use on THIS turn.

    Three sources and no fourth list: the unconditional ones, the dataset ones
    when there are rows, and whatever `affordances.build` has just established
    is true of this workspace (a stored credential, a fitted model, an ordered
    column, a declared signal, a document sitting there unread).

    The affordance block is SCANNED for tool names rather than recomputed,
    because that block IS the computation — `Offer.tools` names the tools that
    make each offer actionable, and `build()` has already dropped every offer
    whose tools this agent cannot call. Re-deriving reachability here would be
    a second opinion about the same workspace, which is the defect pattern this
    codebase keeps paying for.
    """
    tools = list(tools)
    reachable = {t for t in tools if t in _ALWAYS_REACHABLE}
    if dataset_path:
        reachable |= {t for t in tools if t in _DATASET_REACHABLE}
        if objective is not None and not _objective_asks_for_relationship_map(objective):
            reachable.discard("map_relationships")
    if affordance_block:
        reachable |= {
            t for t in tools
            if re.search(r"\b" + re.escape(t) + r"\b", affordance_block)
        }
    return reachable


_RELATIONSHIP_OBJECTIVE_TERMS = re.compile(
    r"\b("
    r"relationship|relationships|relate|relates|association|associations|associate|"
    r"correlation|correlations|correlate|driver|drivers|drives|driving|"
    r"explain|explains|influence|influences|effect|effects|causal|cause|causes|"
    r"map|network|dependency|dependencies|confounder|confounders|"
    r"predictor|predictors|what\s+affects|what\s+determines|moves?\s+with"
    r")\b",
    re.IGNORECASE,
)


def _objective_asks_for_relationship_map(objective: str) -> bool:
    return bool(_RELATIONSHIP_OBJECTIVE_TERMS.search(objective or ""))


#: Sandbox failures whose cause is a harness convention rather than a bug in the
#: model's reasoning, and what to do about each.
#:
#: Deliberately SHORT and deliberately not a linter. A traceback already says
#: what broke; these say what to do, and only for failures where the remedy is
#: a rule of THIS harness that the model could not have inferred from the error.
#: Everything else is left as the raw traceback, which is the honest thing to
#: return for an ordinary programming mistake.
_SANDBOX_REMEDIES: tuple[tuple[str, str, str], ...] = (
    (
        "Invalid format specifier",
        "LABRYNN_RESULT",
        "The braces in a <<<LABRYNN_RESULT>>> block are being read as f-string format "
        "expressions. Build the JSON with json.dumps instead:\n"
        '  print("<<<LABRYNN_RESULT>>>" + json.dumps({"test": "pearson", "feature": f, '
        '"target": t, "r": r, "p_value": p, "n": n}) + "<<<END>>>")\n'
        "Nothing was printed, so the measurement you computed was lost with the step.",
    ),
    (
        "Object of type", "not JSON serializable",
        "A numpy scalar reached json.dumps. Wrap the value: float(x) for a number, "
        "int(n) for a count. `json.dumps` will not serialise numpy types.",
    ),
)


#: An adjusted reading is offered only for columns this file MEASURES as
#: associated with BOTH sides of the pair under test. `multivariate`'s own
#: published default rather than a number chosen here: a column tied to only
#: one of the two cannot explain the link between them.
_ADJUSTED_MIN_STRENGTH = 0.1
#: How many may enter one model, strongest first.
_ADJUSTED_MAX_CONTROLS = 5


def derived_inputs(steps: Iterable[Any], column: str) -> set[str]:
    """Columns THIS RUN computed `column` from, read off its own transform steps.

    A control must not be an input to the thing it is being held fixed against.
    MEASURED on BLADE `amtl`, where the run derived
    ``amtl_rate = num_amtl / sockets`` and `num_amtl` then measured as the
    strongest predictor of `amtl_rate` in the file — it is its numerator. A
    screen that works only on associations cannot see that: the relation is
    real, strong, and arithmetic. The run's own `derive` expression says it
    outright, so it is read rather than inferred.

    BOTH derivation routes are read — `transform_data`'s `derive` op and a
    `frame['name'] = ...` assignment in `run_python` — because a run uses
    whichever is to hand and a screen that covers one of them leaves the other
    hole open. An empty set means "no derivation of that name is in these
    steps", NEVER "this column was not derived": a file that arrived already
    holding the derived column carries no such step, and the caller's note says
    the mediator hazard is not settled by this.
    """
    out: set[str] = set()
    assigned = re.compile(
        r"""\[\s*['"]""" + re.escape(column) + r"""['"]\s*\]\s*=\s*([^\n]+)""")
    for step in list(steps or []):
        tool = getattr(step, "tool", None)
        args = getattr(step, "args", None)
        if isinstance(step, dict):
            tool, args = step.get("tool"), step.get("args")
        args = args or {}
        if tool == "transform_data":
            ops = args.get("ops")
            for op in ops if isinstance(ops, (list, tuple)) else []:
                if (isinstance(op, dict) and op.get("op") == "derive"
                        and str(op.get("name") or "") == column):
                    out |= set(re.findall(
                        r"[A-Za-z_]\w*", str(op.get("expression") or "")))
        elif tool == "run_python":
            for rhs in assigned.findall(str(args.get("code") or "")):
                out |= set(re.findall(r"[A-Za-z_]\w*", rhs))
    # The frame's own name and the library handles are not columns.
    out -= {column, "df", "frame", "data", "pd", "np", "pandas", "numpy"}
    return out


def admissible_controls(
    df: Any, feature: str, target: str, *, exclude: Iterable[str] = (),
) -> tuple[list[str], str]:
    """Columns that MAY be held fixed when testing `feature` -> `target`.

    Returns ``(columns, why)``. `why` says what the screen found when `columns`
    is empty — "nothing qualified" and "this was never looked at" send a run to
    opposite conclusions, so the empty case is never silent.

    THE RULE, stated because a WRONG control set is worse than none:

      1. measured to associate with the TARGET at >= `_ADJUSTED_MIN_STRENGTH`.
         A column that does not move with the outcome cannot change the
         estimate, and admitting it only spends degrees of freedom. Two kinds
         qualify and they are ranked in this order:

           * CONFOUNDER CANDIDATES — also associated with the feature. These are
             the ones that can be biasing the crude estimate, and they are also
             the only ones that can be a mediator or a collider (both of those
             are downstream of the feature, so both move with it). Offered, and
             the caller's note says exactly that.
           * OUTCOME PREDICTORS — associated with the target and NOT with the
             feature. Holding these fixed cannot move the focal estimate's
             expectation; it sharpens it. They are also the SAFE half, for the
             reason above: a column that barely moves with the feature is not
             downstream of it, so it is neither a mediator nor a collider here.

         A column associated with the FEATURE and NOT the target is refused
         outright. It is an instrument-shaped variable, and conditioning on one
         amplifies whatever unmeasured confounding remains rather than
         removing any;
      2. not identifier-like — a near-unique label associates with everything
         and explains nothing (`multivariate.is_identifier_like`);
      3. NOT A RESTATEMENT of either side: association with the feature or with
         the target at or above `verification_engine.NEAR_PERFECT_ASSOCIATION`.
         MEASURED on the `soccer` dyad table (146,028 rows), where
         `confounder_candidates` ranked `playerShort` (1.0 with the feature),
         `photoID` (1.0) and `player` (0.9985) top — every one of them the
         player's own identity, because the skin-tone feature is constant
         within a player. Holding a copy of the feature fixed removes the
         variation under test. Without this rule the default candidate set on
         that file IS the wrong control set;
      4. NOT AN INPUT the run computed the feature or the target from
         (`exclude`, from `derived_inputs`). Holding a derived column's own
         numerator fixed is not adjustment, it is arithmetic;
      5. the model must be able to hold it fixed, which
         `multivariate._design_columns` is ASKED rather than its level cap being
         copied here. One cut-off with two copies is one that drifts.

    WHAT THIS CANNOT DO, and why nothing it returns may be presented as the
    answer: a MEDIATOR (feature -> C -> target) and a COLLIDER
    (feature -> C <- target) associate with both sides exactly as a confounder
    does, and no arrangement of OBSERVED rows tells the three apart. Adjusting
    for either makes the answer worse. So the caller reports the adjusted
    estimate BESIDE the crude one and chooses neither — the same shape as the
    `transform_data` sensitivity probe, and for the same measured reason.

    The measurements themselves are `multivariate`'s: `association_strength`
    (one 0-1 scale across mixed column types), `is_identifier_like` and
    `_design_columns`. Only the two-tier RULE above lives here.
    """
    from app.engines import multivariate as _mv
    from app.engines.verification_engine import NEAR_PERFECT_ASSOCIATION

    confounders: list[tuple[float, str]] = []
    predictors: list[tuple[float, str]] = []
    refused: list[str] = []
    rows = len(df)
    # `or ()` on a pandas Index raises: an Index has no truth value. A defensive
    # fallback that throws is worse than no fallback.
    exclude = set(exclude)
    for name in [str(c) for c in getattr(df, "columns", ())]:
        if name in (feature, target):
            continue
        if name in exclude:
            refused.append(
                f"'{name}' is an input the run computed '{feature}' or '{target}' "
                "from, so it is not a third variable at all")
            continue
        if _mv.is_identifier_like(df[name], rows):
            continue
        with_target = _mv.association_strength(df, name, target)
        if with_target is None or with_target < _ADJUSTED_MIN_STRENGTH:
            continue
        with_feature = _mv.association_strength(df, name, feature)
        if with_feature is None:
            continue
        if max(with_feature, with_target) >= NEAR_PERFECT_ASSOCIATION:
            refused.append(
                f"'{name}' restates the feature or the target (association "
                f"{max(with_feature, with_target)}), so holding it fixed would "
                "remove the variation under test")
            continue
        try:
            _mv._design_columns(df, name)
        except Exception as e:
            refused.append(f"'{name}' cannot enter a model: {e}")
            continue
        # Ranked within a tier by the association that makes it admissible:
        # the WEAKER of the two for a confounder candidate (a column tied
        # strongly to only one side cannot explain the pair), the target one
        # for an outcome predictor.
        if with_feature >= _ADJUSTED_MIN_STRENGTH:
            confounders.append((min(with_feature, with_target), name))
        else:
            predictors.append((with_target, name))
    confounders.sort(reverse=True)
    predictors.sort(reverse=True)
    kept = [n for _, n in confounders + predictors][:_ADJUSTED_MAX_CONTROLS]
    if kept:
        return kept, ""
    if refused:
        return [], (
            "every column associated with '" + target + "' was refused as a "
            "control — " + "; ".join(refused[:_ADJUSTED_MAX_CONTROLS])
        )
    return [], (
        f"no other column in this file is associated with '{target}' at "
        f"{_ADJUSTED_MIN_STRENGTH} or more, so there is nothing here that holding "
        "fixed could change"
    )


def _sandbox_remedy(stderr: str, code: str) -> str:
    """A remedy for a failure whose cause is a convention of this harness.

    Both needles must appear -- one in the error, one in the error or the code
    -- so a generic `ValueError` from the user's own arithmetic does not collect
    an irrelevant lecture about result blocks.
    """
    haystack = stderr + "\n" + code
    for needle, context, remedy in _SANDBOX_REMEDIES:
        if needle in stderr and context in haystack:
            return remedy
    return ""


def _relative_to_workspace(project_id: str, absolute: Any) -> str:
    """An absolute path as the workspace-relative name every tool here takes.

    Degrades to the bare file name rather than raising: a path that will not
    relativise is still more useful named than not named at all, and this runs
    inside an observation the model is about to read.
    """
    if not absolute:
        return ""
    try:
        root = wt.project_root(project_id, create=False).resolve()
        return str(Path(str(absolute)).resolve().relative_to(root)).replace("\\", "/")
    except Exception:
        return Path(str(absolute)).name


def _ranking_labels(
    rows: Any, by: list[str], agg: dict[str, Any],
) -> dict[str, list[str]]:
    """Who a grouped aggregate ranked, and who came first and last.

    `_judge_superlative` grounded on the mere PRESENCE of a ranking, so an
    honest aggregate over one dimension licensed every superlative in the run
    about any other — a ranking by country certified "merchant B is the
    highest" — and a ranking whose top group is C certified the same sentence
    about A, the MINIMUM of that very table. Both were already computed: the
    result rows are in `out['result']`, so recording them costs nothing and no
    file is re-read.

    Silent and empty rather than wrong whenever the answer is not in hand: the
    preview is dropped above RESULT_PREVIEW_ROWS, and with two aggregations
    there is no single measure to be first by. The judge then falls back to the
    subject check alone, which is the behaviour before this and still a
    tightening on the presence check.
    """
    if not isinstance(rows, list) or not rows or not by:
        return {}

    def label(row: Any) -> str:
        return " ".join(str(row.get(c, "")) for c in by).strip()

    rows = [r for r in rows if isinstance(r, dict)]
    labels = [label(r) for r in rows]
    if not all(labels):
        return {}
    out: dict[str, list[str]] = {"ranked_candidates": labels}
    measures = [k for k, v in (agg or {}).items() if isinstance(v, str)]
    if not measures:
        numeric = [
            k for k in rows[0]
            if k not in by
            and all(not isinstance(r.get(k), bool) and isinstance(r.get(k), (int, float))
                    for r in rows)
        ]
        if len(numeric) == 1:
            measures = numeric
    if len(measures) != 1:
        return out
    scored: list[tuple[float, str]] = []
    for row, name in zip(rows, labels):
        value = row.get(measures[0])
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return out
        scored.append((float(value), name))
    # TIES ARE PLURAL. Two groups level at the maximum both answer "which is
    # highest", and reporting one of them as the winner would refuse a true
    # sentence about the other.
    high, low = max(s[0] for s in scored), min(s[0] for s in scored)
    out["ranked_top"] = [n for v, n in scored if v == high]
    out["ranked_bottom"] = [n for v, n in scored if v == low]
    return out


def compressed_rules(reachable: Iterable[str]) -> list[Section]:
    """SYSTEM_RULES with the TOOLS block reduced to what this turn can act on.

    Everything outside the TOOLS block is passed through untouched: HOW TO
    THINK, the hard constraints and the reporting rules apply whatever the
    workspace holds, and trimming those would be trading correctness for
    tokens. The saving is entirely in tool specifications the model could not
    act on this turn.

    Returns `Section`s rather than bare strings so the context panel can report
    rules and tool specifications as separate line items. They behave very
    differently under pressure — the rules are irreducible and the tool block
    is the part that compresses — and a panel that adds them together hides the
    only lever there is. The rendering is byte-identical either way.
    """
    reachable = set(reachable)
    out = [Section(CAT_SYSTEM, line) for line in SYSTEM_RULES[:_TOOLS_START]]
    compressed = False
    for name, block in TOOL_CATALOGUE:
        if name in reachable:
            out.extend(Section(CAT_TOOLS, line) for line in block)
        else:
            out.append(Section(CAT_TOOLS, _headline(block[0])))
            compressed = True
    if compressed:
        out.append(Section(CAT_TOOLS, _ONE_LINE_NOTE))
    out.extend(Section(CAT_SYSTEM, line) for line in SYSTEM_RULES[_TOOLS_END:])
    return out


def _property_owners() -> dict[str, set[str]]:
    """Which tools take each ACTION_SCHEMA property, read off the TOOLS block.

    The signatures in that block already list every argument —
    `test_hypothesis(path, feature, target, controls, stratify_by)` — so this
    is the existing fact read back, not a second property-to-tool table that
    would have to be maintained beside it.

    `design_pipeline(action, ...)` is the one signature written with an
    ellipsis, and it owns every property no other signature claims. That is
    exactly what the `...` stands for, and it is checked mechanically: if a
    property stops belonging to design_pipeline, it appears in some other
    signature and moves there by itself.
    """
    owners: dict[str, set[str]] = {}
    for name, block in TOOL_CATALOGUE:
        m = _SIGNATURE.match(block[0])
        if not m:
            continue
        for arg in m.group(2).split(","):
            arg = arg.strip()
            if arg and arg != "...":
                owners.setdefault(arg, set()).add(name)
    # AND WHAT `_dispatch` ACTUALLY READS -- because the block above reads
    # PROSE, and prose drifts from the code it describes. It had, five ways:
    # `family` was filed under design_pipeline while `train_model` reads it,
    # `objective` under delegate while design_pipeline reads it, and `target`
    # listed five tools where eight read it -- so `record_hypothesis` lost its
    # `target` description on exactly the turns it was the reachable tool.
    # `query_graph`'s signature was written `(target|column|why)`, which splits
    # on commas into ONE argument named "target|column|why", so its three real
    # arguments had no owner at all and fell through to the design_pipeline
    # catch-all below.
    #
    # THE CODE WINS, BUT ONLY ABOUT TOOLS IT CAN SEE. A union would keep the
    # prose's wrong owners beside the right ones -- `output_path` would stay
    # `run_python`'s, which does not read it -- and this table decides which
    # descriptions ride in EVERY call, so a wrong owner is prose paid for on
    # turns that cannot use it.
    #
    # BUT A FLAT REPLACEMENT IS WRONG TOO, AND IT REGRESSED HERE FIRST:
    # `delegate` hands the whole action to a subagent rather than reading keys
    # off it, so no `action.get` names `objective` in its branch and the
    # replacement took `objective` away from the one tool that REQUIRES it.
    # `finish` and `summarise` are answered by the loop and are not in the
    # branch table at all. So a prose owner survives unless the dispatcher was
    # readable for that tool and did not read that argument -- silence from a
    # branch nobody can read is not evidence.
    readable = set(_arguments_each_tool_reads())
    derived = _owners_from_dispatch()
    for arg in set(owners) | set(derived):
        owners[arg] = (owners.get(arg, set()) - readable) | derived.get(arg, set())
    for prop in ACTION_SCHEMA["properties"]:
        if prop not in owners and prop not in _TURN_PROPERTIES:
            owners.setdefault(prop, set()).add("design_pipeline")
    return owners


PROPERTY_OWNERS: dict[str, set[str]] = _property_owners()


#: line. `compressed_action_schema` applies that to the WHOLE enum now, so this
#: set has nothing left to widen; SCULPTOR holds the deletion. THE BAG outlives
#: it: a catch-all requiring nothing, source of every junk key in 62 runs.
_ALWAYS_PRECISE = frozenset({"search_files"})


def compressed_action_schema(reachable: Iterable[str]) -> dict[str, Any]:
    """ACTION_SCHEMA with prose the system prompt already carries taken out.

    The wire schema costs ~2,058 tokens on EVERY call, and most of it is
    property descriptions restating at greater length what the TOOLS block
    says. That is one fact enumerated twice in the most expensive place in the
    prompt.

    What survives, and why:

      * EVERY property, with its type. Nothing is removed. An undeclared key is
        dropped by a provider validating against this schema, and four separate
        comments in ACTION_SCHEMA record what that cost: `args`, `name`,
        `query`, `slug` and `value_key` each reached `_execute` empty while the
        model believed it had sent them. A key with no description still gets
        through; a key that is not there does not.
      * every `enum`. Those are machine constraints, not prose — dropping one
        would change what the model is allowed to emit.
      * the first sentence of the description for a property belonging to a
        tool whose FULL specification is in this turn's prompt, and for
        `thought`, `tool` and `answer`, which describe the turn rather than a
        tool.

    A property whose only tools are one-liners this turn loses its description,
    because the thing it was explaining is not in the prompt either.

    AND ITS NESTED SHAPE, for the same reason and on the same condition. The
    rule above keeps EVERY property and drops only prose, which was right while
    every argument was a scalar. A structured argument breaks that: `claims`
    declares nine sub-properties and `results` six, and all fifteen rode in the
    wire schema of every call in every workspace -- including the ones with no
    paper in them, where the tool that takes them is not reachable and its
    specification is not in the prompt. Measured: the two of them took the
    per-call preamble from 8,638 tokens to 8,959 against a ceiling of 8,640.
    `ops`, `also`, `headers`, `params` and `credentials` were paying the same
    tax more quietly.

    THE TOP-LEVEL KEY AND ITS TYPE STILL SURVIVE, which is the part the four
    comments in ACTION_SCHEMA are about: a key that is not declared is dropped
    by a validating provider, and `args`, `name`, `query`, `slug` and
    `value_key` each reached `_execute` empty that way. Nothing here removes a
    key. What it removes is the INNER detail of a key belonging to a tool this
    prompt does not describe -- and a model cannot fill in a structured
    argument for a tool it was not offered, so the detail has nothing to
    inform.
    """
    reachable = set(reachable)
    out = json.loads(json.dumps(ACTION_SCHEMA))
    # On the COPY, never on `ACTION_SCHEMA` itself: the flat schema is held to
    # the cross-provider portable subset and `minLength` is not in it. See
    # `_forbid_empty_strings`.
    _forbid_empty_strings(out)
    for prop, spec in out["properties"].items():
        keep = prop in _TURN_PROPERTIES or bool(
            PROPERTY_OWNERS.get(prop, set()) & reachable
        )
        description = spec.get("description")
        if description:
            if keep:
                spec["description"] = _clip(description)
            else:
                spec.pop("description", None)
        if keep:
            continue
        # An `enum` is a machine constraint and stays wherever it is, nested or
        # not -- dropping one would change what the model may emit, which is
        # the line this whole function does not cross.
        if "enum" not in json.dumps(spec.get("items") or {}):
            spec.pop("items", None)
        if "enum" not in json.dumps(spec.get("properties") or {}):
            spec.pop("properties", None)
            spec.pop("required", None)
    # THE BRANCH SET IS THE ENUM, not `reachable`: a tool the model may NAME is a
    # tool whose argument contract it has been SHOWN. MEASURED, six runs, 101 steps
    # -- 53 went to five tools that never succeeded once, 37 to `test_precedence`,
    # and in all 37 the model sent no `feature`/`target` but sent `value_key`
    # (publish_signal's) and `values_path` (reproduce's) out of the catch-all's
    # shared bag, while that branch declared `required: [thought,tool]`. NOT the
    # other direction: with no dataset `reachable_tools` returns five tools, none
    # of which acquires anything, so narrowing the enum costs an empty workspace
    # every route in -- EMITTABLE and UNSPECIFIED are separable. `reachable` still
    # decides DESCRIPTIONS above, so an unreachable tool gains its `required` list
    # and its own properties, no prose: +450 tokens, in the CACHED prefix.
    return _as_union(out, set(out["properties"]["tool"]["enum"]), described=reachable)


#: Arguments a tool CANNOT RUN WITHOUT, declared once.
#:
#: MEASURED, and the measurement is the reason this exists. Alpha task 01A died
#: here: the model emitted
#:
#:     {"tool": "test_hypothesis", "path": "...", "feature": "programme",
#:      "falsifier": "...", "answer": "N/A"}
#:
#: with NO `target` key at all -- while its own `thought` on the same call read
#: "test_hypothesis with feature='programme', target='exam_score'". It knew the
#: answer and did not put it in the object.
#:
#: The cause was the schema's SHAPE. `ACTION_SCHEMA` is 44 flat properties, all
#: optional, shared across every tool, so nothing structural connects `target`
#: to `test_hypothesis` -- and the model filled a few plausible keys from the
#: bag and stopped. Measured on the real prompt, 3 asks each:
#:
#:     flat bag (as shipped)          target present 0/3
#:     flat bag + a prose contract    target present 0/3  (and 2 unparseable)
#:     discriminated union            target present 3/3
#:
#: The prose row matters: TELLING the model which arguments are required does
#: not work, and made parsing worse. Only the structure worked. An earlier pass
#: in this codebase concluded the opposite and left the flat schema alone -- it
#: had tested whether the response PARSED, which it always did, rather than
#: whether the arguments were COMPLETE, which is what the run needed.
#:
#: One table, three consumers: the union branches below, the `_execute` guards
#: that are the runtime backstop, and `test_tool_contract.py`, which fails if a
#: guard exists for a tool that is not named here or vice versa.
REQUIRED_ARGS: dict[str, tuple[str, ...]] = {
    "profile_dataset": ("path",),
    "rank_signals": ("path", "target"),
    "screen_leakage": ("path", "target"),
    "map_relationships": ("path",),
    # `path` ONLY. `version` and `output_path` are what separate a restore from
    # a listing, so requiring either would forbid the listing -- which is the
    # call that has to come first, because it is where the version ids the
    # restore takes are printed.
    "artifact": ("path",),
    "inspect_rows": ("path",),
    "test_hypothesis": ("path", "feature", "target"),
    "test_precedence": ("path", "feature", "target"),
    "train_model": ("path", "target"),
    "transform_data": ("path", "ops"),
    "record_hypothesis": ("hypothesis", "falsifier"),
    "run_python": ("code",),
    "read_file": ("path",),
    "write_file": ("path", "content"),
    "edit_file": ("path", "old_string", "new_string"),
    "search_files": ("regex",),
    "read_document": ("path",),
    "fetch_source": ("url",),
    "open_page": ("url",),
    "fetch_api": ("url",),
    "read_page": ("url",),
    "web_search": ("query",),
    "publish_signal": ("slug", "value_key", "path"),
    "delegate": ("subagent", "objective"),
    # EMPTY, and that is the honest declaration. `reproduce` needs `claims` OR
    # `results` and this table is a conjunction -- there is no way to say
    # "either" in it, and marking both required would forbid the two-turn shape
    # the protocol is built on (register early, submit later). Declared rather
    # than omitted so the drift guard in `test_required_args` stays meaningful:
    # the tool IS in the table, and what it says is that no single argument is
    # unconditionally needed.
    "reproduce": (),
    "finish": ("answer",),
    # `cites` is required, because a finish door whose binding is optional
    # is the prose door under a second name -- and the prose door already
    # exists and keeps working. A run with nothing to bind calls `finish`.
    "finish_with_claims": ("answer", "cites"),
    "summarise": ("answer",),
}
# THE SECOND HALF OF THE WITHDRAWAL. `test_engine_discovery` cross-checks this
# table against the schema enum and caught the gap within the hour: an argument
# contract for a tool the schema does not declare is a promise about a door
# that is not there.
if not OFFER_FINISH_WITH_CLAIMS:
    REQUIRED_ARGS.pop("finish_with_claims", None)


def schema_properties(schema: dict[str, Any]) -> dict[str, Any]:
    """Every property an action schema can carry, whatever shape it is in.

    `compressed_action_schema` returns a discriminated union, so there is no
    single top-level `properties` map any more — each branch carries only the
    arguments its own tool takes, which is the point. Callers that want to ask
    "does this schema still describe `target`", or "is the tool enum intact",
    need the merged view, and deriving it here means they do not each walk
    `anyOf` slightly differently.

    A property present on several branches is returned once. Where branches
    disagree (they should not; every branch is built from the same flat
    schema), the first wins, and `test_prompt_compression` asserts they agree.
    """
    if "properties" in schema:
        return schema["properties"]
    merged: dict[str, Any] = {}
    for branch in schema.get("anyOf", []):
        for name, spec in branch.get("properties", {}).items():
            if name == "tool":
                # Per-branch the enum is ONE tool -- that is the discriminator.
                # Merged, the honest answer is every tool any branch allows.
                existing = merged.setdefault("tool", {**spec, "enum": []})
                for value in spec.get("enum", []):
                    if value not in existing["enum"]:
                        existing["enum"].append(value)
            else:
                if "type" not in spec:
                    declared = ACTION_SCHEMA.get("properties", {}).get(name, {})
                    if "type" in declared:
                        spec = {**spec, "type": declared["type"]}
                merged.setdefault(name, spec)
    return merged


def _nullable(spec: dict[str, Any]) -> dict[str, Any]:
    """An optional argument, with `null` admitted as the spelling for "unused".

    THREE WAYS TO SAY "I AM NOT USING THIS", AND ONLY ONE WAS LEGAL. A model
    declines an optional argument by omitting the key, by sending `""`, or by
    sending `null`; `meaningful_args` already treats all three as absent, and
    `schema.null_stripped` documents the wire profile as "every field required,
    optionality expressed as a nullable union, so an absent answer arrives as
    null". The action schema admitted only omission.

    MEASURED, BLADE `reading`, and it was latent for as long as the union has
    existed. With `""` still legal the model spelled it that way and the harness
    quietly discarded it. The moment `minLength` closed that spelling the model
    moved to `null` -- and the whole run died on

        structured output failed on every available strategy
        (forced_tool, prompt_extract): $.stratify_by: expected type
        ['string'], got NoneType

    three steps in, having already filtered the dataset. Verified pre-existing
    by validating the same payload against a schema with every `minLength`
    stripped: identical error.

    So the two changes belong together. Refusing `""` without admitting `null`
    does not remove a bad spelling, it removes the LAST WORKING ONE for a model
    that emits every key in the schema.

    AND THE ENUM HAS TO BE WIDENED WITH THE TYPE. `enum` is a separate
    constraint that knows nothing about `type`, so widening one and not the
    other ADVERTISED `["string", "null"]` on the wire and then refused the null
    a strict decoder duly sent:

        $.direction: value None not in enum
        ['positive', 'negative', 'nonzero', 'null']

    -- on an OPTIONAL argument, over an enum that contains the STRING "null", so
    the spelling that merely READS as unused passed and the one the schema
    itself offered did not. `client._with_repair_turn` then tells the model to
    "use null instead", which is the value just rejected: a loop assembled out
    of two halves of one change. `direction` and `effect_measure` are the two
    live cases. `schema.validate` carries the same reconciliation as a backstop
    for any nullable enum built elsewhere.
    """
    types = spec.get("type")
    if types is None:
        return dict(spec)
    allowed = list(types) if isinstance(types, list) else [types]
    if "null" in allowed:
        return dict(spec)
    widened = {**spec, "type": [*allowed, "null"]}
    enum = spec.get("enum")
    if isinstance(enum, list) and None not in enum:
        widened["enum"] = [*enum, None]
    return widened


_STRUCTURED_FALSIFIER_PROPERTY: dict[str, Any] = {
    "anyOf": [
        {"type": "string"},
        {
            "type": "object",
            "properties": {
                "statistic": {"type": "string"},
                "comparator": {
                    "type": "string",
                    "enum": ["<=", ">=", "<", ">", "==", "!="],
                },
                "threshold": {"type": "number"},
            },
            "required": ["statistic"],
        },
    ],
    "description": "For record_hypothesis: the observation that would prove it WRONG.",
}


def _branch_property_spec(tool: str, name: str, spec: dict[str, Any]) -> dict[str, Any]:
    """Per-tool schema refinements that the portable flat schema cannot carry."""
    if tool == "record_hypothesis" and name == "falsifier":
        return json.loads(json.dumps(_STRUCTURED_FALSIFIER_PROPERTY))
    return spec


def _as_union(
    flat: dict[str, Any],
    precise: set[str],
    *,
    described: Optional[set[str]] = None,
) -> dict[str, Any]:
    """One branch per PRECISE tool, each declaring what that tool requires.

    `precise` is NOT the prompt's reachable set. A branch costs a handful of
    tokens and a specification costs hundreds, so a tool can be a one-line
    headline in the prose and still be structurally pinned here. CORRECTED:
    this said the caller hands over "the reachable set widened by
    `_ALWAYS_PRECISE`"; it hands over the WHOLE ENUM.

    Derived from the flat schema rather than written beside it: the property
    types, enums and surviving descriptions are whatever the compression step
    just produced, so this cannot describe a property differently from the
    schema it is built out of. Which properties a branch carries comes from
    `PROPERTY_OWNERS` -- the table already parsed out of the TOOLS block
    signatures -- so a tool that gains an argument in its documented signature
    gains it here, with no second list to update.

    `thought` and `tool` are on every branch: one is the turn's reasoning and
    the other is the discriminator. Tools with no entry in `REQUIRED_ARGS` get
    a branch with no required arguments, which is the honest rendering of "this
    tool takes nothing it cannot do without" and NOT a silent omission.
    """
    props = flat["properties"]
    every = list(flat["properties"]["tool"]["enum"])
    tools = [t for t in every if t in precise]
    if not tools:
        return flat

    described = precise if described is None else set(described)
    branches: list[dict[str, Any]] = []
    for tool in tools:
        owned = {p for p, owners in PROPERTY_OWNERS.items() if tool in owners}
        required = tuple(a for a in REQUIRED_ARGS.get(tool, ()) if a in props)
        # `thought` FIRST, deliberately, and a note about why it stays there.
        #
        # It was briefly moved LAST on the theory that a truncated reply keeps
        # its first fields, so the answer should lead. That theory was wrong
        # about the facts: the failing finish turns on DABstep 1681 used 760 to
        # 3,710 output tokens against a cap of 65,536 and reported
        # `finish_reason=stop`. NOTHING WAS TRUNCATED -- the model emitted
        # `{"thought":"...","tool"` and stopped of its own accord, which is a
        # malformed generation and not a budget problem.
        #
        # And the reorder would have cost something real: a model that reasons
        # in `thought` would have had to commit to `answer` before writing the
        # reasoning that produces it. Optimising the wrong thing, in the
        # direction that hurts.
        fields: dict[str, Any] = {
            # WITHOUT ITS DESCRIPTION, for the reason the `tool` comment below
            # gives and with a bigger number behind it. `thought` is on every
            # branch, so one 60-character sentence about the TURN was repeated
            # once per tool: 1,020 of the union's 2,175 description characters
            # — 47% of the whole budget — to say a single thing seventeen times.
            #
            # It stayed only because SYSTEM_RULES never mentioned `thought`, so
            # the schema was the one place the model was told what the field is
            # for. The fix is not to strip it but to MOVE it: the action-format
            # line at the top of SYSTEM_RULES now says it once, which is what
            # "ACTION_SCHEMA with prose the system prompt already carries taken
            # out" has always meant. The flat schema keeps its copy.
            "thought": {k: v for k, v in props["thought"].items()
                        if k != "description"},
            # The discriminator. A single-value enum is what lets a provider
            # pick the branch, and what stops the model answering with one
            # tool's name and another tool's arguments -- which is the exact
            # failure this replaces.
            #
            # WITHOUT ITS DESCRIPTION, by the rule two comments below: prose is
            # carried where a wrong value costs a step. A one-member enum admits
            # no wrong value, so "The tool to invoke, or 'finish' when the
            # objective is answered" is repeated once per branch to describe a
            # choice the branch has already made. The flat schema keeps it --
            # there the enum really is the whole tool list and the sentence is
            # doing work.
            "tool": {k: v for k, v in props["tool"].items() if k != "description"}
                    | {"enum": [tool]},
        }
        # `owned | required` and deliberately NOT `| _TURN_PROPERTIES`. The only
        # turn property beyond the two already above is `answer`, and it belongs
        # to `finish`/`summarise` — `PROPERTY_OWNERS` says so, read off their
        # signatures. Offering it on all twelve branches cost tokens twelve
        # times AND invited exactly what the probe caught: a `test_hypothesis`
        # action carrying `"answer": "N/A"`, and on one sample `"answer":
        # "string | null (only when tool is finish/summarise; null otherwise)"`
        # — the model echoing the field's own description back as its value
        # because the field was there and had nothing true to put in it.
        for name in sorted(owned | set(required)):
            if name in props and name not in ("thought", "tool"):
                spec = _branch_property_spec(tool, name, props[name])
                # A description is carried on the arguments the model can OMIT,
                # and dropped on the ones it cannot. This is the reverse of what
                # it was, and the reversal is the point.
                #
                # The old rule kept prose on the REQUIRED arguments, reasoning
                # that a wrong value costs a step. But `required` on this branch
                # makes omission impossible -- the model is compelled to send
                # `path`, and "File path for read/write/edit_file." adds nothing
                # to the name. An OPTIONAL argument is the one that needs
                # arguing for: nothing forces it, the one-line signature in the
                # TOOLS block names it without saying what it does, and if the
                # model never reaches for it the capability may as well not
                # exist.
                #
                # MEASURED, BLADE `reading`. `test_hypothesis` takes `controls`,
                # which turns a bivariate correlation into an adjusted model,
                # and `stratify_by`, which is how a Simpson's-paradox reversal
                # is detected. Both arrived as bare `{"type": "array"}` /
                # `{"type": "string"}`. The run used neither, and 22 of BLADE's
                # 23 annotated transforms for that dataset exist to build
                # exactly the control variables it never adjusted for.
                #
                # IT IS ALSO CHEAPER. Measured on a dataset turn: the required
                # descriptions cost ~323 tokens, the optional ones ~267 -- so
                # the swap is ~57 tokens UNDER where it started, against a
                # preamble already sitting exactly on its 8,640 ceiling.
                if tool not in described or name in required:
                    fields[name] = {
                        k: v for k, v in spec.items() if k != "description"
                    }
                else:
                    fields[name] = _nullable(spec)
        branches.append({
            "type": "object",
            "properties": fields,
            "required": ["thought", "tool", *required],
        })

    # ONE branch for everything compression reduced to a headline, so the enum
    # a client sees is still the WHOLE enum.
    #
    # Without it the union would narrow what may be CALLED, not just what is
    # described -- and the one-line note in the TOOLS block promises the
    # opposite: "Call one anyway and the harness replies with exactly the
    # arguments it wants." A model that took that promise literally would have
    # its call rejected by the schema before the harness ever saw it. It
    # carries no required arguments, because that promise is precisely how an
    # unspecified tool is meant to be discovered.
    rest = [t for t in every if t not in precise]
    if rest:
        # It carries EVERY property those tools own, not just the turn ones. A
        # provider validating against this schema DROPS an undeclared key
        # silently, and four comments in ACTION_SCHEMA record what that cost
        # the last time it happened: `args`, `name`, `query`, `slug` and
        # `value_key` each arrived at `_execute` empty while the model believed
        # it had sent them. Narrowing this branch to `thought`/`tool` would
        # reproduce that for every compressed tool at once.
        owned = {p for p, owners in PROPERTY_OWNERS.items() if owners & set(rest)}
        branches.append({
            "type": "object",
            "properties": {
                "thought": props["thought"],
                "tool": {**props["tool"], "enum": rest},
                **{n: props[n] for n in sorted(owned | _TURN_PROPERTIES)
                   if n in props and n not in ("thought", "tool")},
            },
            "required": ["thought", "tool"],
        })
    return {"anyOf": branches}


def preamble_tokens(reachable: Iterable[str]) -> int:
    """The static per-call cost of a prompt for an agent holding `reachable`.

    Rules plus the WIRE form of the schema, which is what the client actually
    appends to the stable prefix — measuring the raw dict instead would report
    a number no call ever pays. Exported so the loop and
    `test_prompt_compression` measure the same thing rather than two things.
    """
    # `_prepare_schema` is the client's own portability pass, so measuring its
    # output measures the bytes a call actually pays for. Measuring the raw
    # dict instead would report a number no call ever sees.
    from app.engines.llm.client import _prepare_schema

    _, wire, _ = _prepare_schema(compressed_action_schema(reachable))
    return (
        estimate_tokens("\n\n".join(compressed_rules(reachable)))
        + estimate_tokens(json.dumps(wire, sort_keys=True))
    )


#: How much of a string ARGUMENT a persisted step keeps. Raised from 400.
#:
#: MEASURED on the live corpus (274 projects / 291 runs / 426 steps), reading
#: `steps.payload -> agentAction.args`: of 69 `run_python` steps, **54 end in
#: the truncation ellipsis**, and the length histogram is flat against the old
#: cap -- 13 under 200, 1 at 200-299, 1 at 300-399, 54 pinned at 400-499. 78%
#: of every piece of analysis code this system has ever run is unreproducible
#: from its own record. One `write_file` `content` was clipped the same way.
#:
#: THE CODEBASE ALREADY KNEW. `_promote_to_pipeline` below passes `s.args`
#: rather than `s.to_dict()` with the note "a pipeline saved from truncated
#: source is a pipeline of syntax errors". ONE consumer was given a bypass and
#: the clip stayed for the persisted row, `handoff`, `run_ledger`,
#: `partial_report` and replay -- every reader that has to answer "what did it
#: actually run?".
#:
#: WHY 4,000 AND NOT A NEW NUMBER. `replay.Procedure.as_meta()` already clips
#: the procedure SOURCE at 4,000 when it travels with the evidence, so this is
#: the repository's existing answer for this exact artifact rather than a third
#: opinion about it.
#:
#: AND THE TRUE LENGTHS ARE KNOWN. `store.agent_step_record` writes the
#: untruncated source beside the clipped copy as `codeSnippet`, so the real
#: distribution is measurable: n=69, min 102, median 807, mean 876, p90 1,614,
#: max 4,949 -- **exactly 1 of 69 over 4,000**. The ceiling keeps 68 of 69
#: scripts this system has ever run whole.
#:
#: WHAT IT COSTS. Nothing on the prompt: `Step.to_dict` feeds `LoopResult`
#: serialisation and nothing the model reads (pinned by
#: `test_a_step_record_keeps_the_code_it_ran`). On disk, 35,357 characters
#: across the entire corpus -- 35 KB on a 20.8 MB database, 0.17% -- against a
#: row that ALREADY writes an uncapped `observation`, measured at a maximum
#: payload of 444,423 characters. The clip never was what protected row size.
#:
#: STILL CAPPED, AND STILL HONEST: past the ceiling the ellipsis stays, because
#: a record that silently stops mid-source is the defect, not the length.
_ARG_CEILING = 4_000


@dataclass
class Step:
    """One model decision and the real result of executing it."""

    index: int
    thought: str
    tool: str
    args: dict[str, Any]
    observation: str
    ok: bool
    duration_sec: float
    error_class: Optional[str] = None
    #: The EvidenceKind this step's output actually entered the ledger as, or
    #: None. Recorded per STEP rather than re-derived from the tool name because
    #: `run_python` is now conditional: the same tool grounds when it emitted a
    #: result block the harness independently re-derived, and does not when it
    #: merely printed. A lookup by tool name cannot tell those apart.
    grounding_kind: Optional[str] = None
    #: Workspace-relative files this step WROTE, as the tool that wrote them
    #: reported. Needed by pipeline promotion, which otherwise re-derives a
    #: step's outputs from its arguments -- and cannot, for a tool that chooses
    #: its own output name. `fetch_source` names the file after the URL and
    #: `read_document` after the source stem, so promotion saw the later steps
    #: reading files no earlier step appeared to write, called them stale reads
    #: and dropped them: a paper reproduction promoted to a pipeline that read
    #: the paper and fetched the data and then did none of the analysis.
    #: REPORTED, not guessed. The capability already returns the path it wrote.
    produced: list[str] = field(default_factory=list)
    #: DID THE AUTHORSHIP CHECK RUN FOR THIS STEP, and did it answer. None means
    #: the step was never watched (its tool cannot write and its inputs were
    #: clean), which is a different fact from "it was watched and the check could
    #: not be taken".
    #:
    #: `_workspace_snapshot` fails open: it returns nothing on any exception, and
    #: `_note_model_writes` then marked nothing. A snapshot failure therefore
    #: read, everywhere downstream, as "this step wrote no files" -- provenance
    #: silently switched off for that step with nothing saying so, on the one
    #: step where a file could appear unattributed. `Check(ran=False)` is the
    #: honest value: unknown is not clean.
    provenance: Optional[_Check] = None
    #: The routes the harness enumerated when it refused this call, verbatim
    #: from `Recovery.options`. Empty on every step that was not refused.
    #:
    #: MEASURED, FIELD_01 F8: `Recovery.to_dict()` has carried an `options` key
    #: since the recovery contract landed, and `Step.to_dict()` had no field for
    #: it -- so 0 of 67 filed steps carried one, and the only trace of a
    #: harness-computed route set was the prose glued onto the refusal note.
    #: A reader of the artifact could not tell an exhausted refusal from one
    #: taken with three routes still open, which is the exact question the stop
    #: gate is criticised for not asking.
    #:
    #: THE SAME TUPLE, NOT A RESTATEMENT. Re-deriving the set here would be a
    #: second opinion about one fact, and the two would disagree first on the
    #: run that mattered.
    options: tuple = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index, "thought": self.thought, "tool": self.tool,
            "args": {k: (v[:_ARG_CEILING] + "…"
                         if isinstance(v, str) and len(v) > _ARG_CEILING else v)
                     for k, v in self.args.items()},
            "observation": self.observation, "ok": self.ok,
            "durationSec": round(self.duration_sec, 3), "errorClass": self.error_class,
            "groundingKind": self.grounding_kind,
            "produced": list(self.produced),
            # ABSENT, NOT EMPTY, when there were none -- the rule
            # `Recovery.to_dict` already states for the same value, for the same
            # reason: a key carrying `[]` on every step is a change to what a
            # default run writes down.
            **({"options": list(self.options)} if self.options else {}),
            # `ran` FIRST and on its own key, because collapsing it into a
            # boolean is the mistake `Check` exists to make impossible.
            "provenance": (
                None if self.provenance is None
                else {"ran": self.provenance.ran, "passed": self.provenance.passed,
                      "why": self.provenance.why}
            ),
        }


#: Every stop reason, and what the user would have to DO about it. The loop used
#: to flatten four of these into "no_model", so a budget refusal (restart the
#: run) was reported as a missing provider (go and buy an API key) — a message
#: that sends the user to fix something that was never broken.
STOP_REASONS: dict[str, str] = {
    "finished": "The agent answered the objective and called finish().",
    "max_steps": "The step ceiling was reached before the agent finished. The work so far "
                 "stands; the conclusion does not. Re-run with a higher max_steps.",
    # Kept as "no_model" rather than renamed to "no_provider": this is the one
    # case where that name was always TRUE, and it is the value the API branches
    # on to fall back to the deterministic graph. The bug was the other three
    # causes wearing this name, not this name.
    "no_model": "No language model is configured. Set OPENROUTER_API_KEY for the "
                "default OpenRouter model, set another provider key, or use the "
                "deterministic pipeline, which needs no model at all.",
    # Distinct from "no_model" on purpose: a key that is ABSENT and a key that is
    # REJECTED need different actions, and the run used to report a 401 as
    # "schema_failure — try a different model", which fixes neither.
    "auth_failed": "The provider rejected the API key. Set a valid key for this provider in "
                   "backend/.env and restart; no other model will help.",
    "budget_exhausted": "The run's token/call budget was refused before the first step. "
                        "Start a new run, or raise the budget.",
    # NOT `budget_exhausted`, and NOT `failed`. The alpha run measured a
    # Simpson's-paradox reversal correctly — crude coefficient -5.804, sign
    # flipping inside district — and then hit the ceiling and filed
    # `runStatus=failed`, `answer=None`, zero findings. The analysis was right
    # and the deliverable was deleted. A run that ran out of room after
    # measuring something real has produced work, and saying otherwise destroys
    # it. Same shape as `max_steps`: the work so far stands, the conclusion does
    # not — except that here the harness writes the work up rather than
    # discarding it, because there is no budget left to ask the model to.
    "budget_partial": "The token budget ran out before the agent wrote its conclusion, so "
                      "the harness reported what had actually been measured, and what is "
                      "still open. Those measurements stand; the conclusion is NOT the "
                      "agent's and was never reached. To finish the argument, "
                      + _RERUN_HIGHER_BUDGET + ".",
    "provider_unreachable": "The configured provider could not be reached (circuit breaker "
                            "open after repeated transport failures). Wait and retry.",
    "schema_failure": "The model returned output that did not satisfy the action schema on "
                      "every strategy. Try a different model.",
    "model_unavailable": "The model layer stopped answering partway through the run. The "
                         "steps already executed are real; the run is incomplete.",
    "futile_loop": "The agent kept calling a tool the harness had already proved futile. "
                   "The harness stopped the loop and reported the measurements already "
                   "made; rerunning the same tool call will not add evidence.",
    # NOT `schema_failure` ("try a different model") and NOT `model_unavailable`
    # ("the layer stopped answering"). The PROMPT exceeded the model's input
    # window: the provider answered, the key is fine, and the model is fine. It
    # gets its own door because it is the one stop whose remedy is about the
    # RUN'S DATA rather than the provider — and because it used to arrive here
    # wearing `schema_failure`'s clothes, having stripped three capabilities off
    # the model on the way. See `_CONTEXT_ERRORS` in llm/client.py.
    "context_overflow": "The prompt exceeded the model's input context window. Nothing is "
                        "wrong with the model or the key: re-run with less in context (a "
                        "narrower question, fewer or smaller files), or use a model with a "
                        "larger context window.",
    # The model ANSWERED, and the answer was no. This was reported as
    # `model_unavailable` — identical to a dropped TCP connection — so the user
    # was told the provider had gone away and retried a request that will be
    # refused the same way every time.
    "model_refused": "The model declined to answer on safety grounds. It did reply; it "
                     "refused. Re-phrase the objective or use a different model — retrying "
                     "the same request will be refused identically.",
    # NOT a synonym for "finished with warnings". The agent produced an answer
    # and the gate could not trace part of it to anything the harness measured,
    # after every revision it was allowed. The measurements stand; the answer is
    # not certified, and `run_status` reports it as failed for the same reason
    # `max_steps` does — a run recorded as a success is one nobody goes back to.
    "uncertified": "The agent's answer made claims nothing in the run supports, and it could "
                   "not revise them away within its attempts. The steps and measurements "
                   "stand; the conclusion is NOT certified. Re-run, or ask a narrower "
                   "question the data can answer.",
    # NOT a failure, and deliberately not `uncertified`.
    #
    # `uncertified` means "the answer was not supportable". This means "there
    # is no answer to support" — the question asks about something the data
    # does not contain, or rests on a premise the data does not establish.
    # Collapsing the two would tell a user to re-run and ask more carefully
    # when the honest report is that they already asked clearly and the answer
    # is not there.
    #
    # Distinct from `max_steps` for the same reason: running out of room is a
    # fact about the budget, and this is a fact about the question. A run that
    # establishes one is often the most expensive and most useful thing the
    # product can do.
    "unanswerable": "The question cannot be answered from the data available. This is a "
                    "FINDING, not a failure: the run established what is missing and says "
                    "so, rather than assembling an answer the evidence does not support.",
    # NOT `uncertified` and NOT `unanswerable`, and both distinctions are the
    # point.
    #
    # `uncertified` says the answer MADE CLAIMS nothing supports. This fires
    # when the answer made no extractable claim at all, which is why the claim
    # gate never saw it, so `uncertified`'s own sentence would be false of
    # every run that arrives here.
    #
    # `unanswerable` says the DATA cannot answer the question. A run whose
    # ledger is empty measured none of the data and has established nothing
    # about it — including that. Sending this traffic there would launder an
    # unmeasured assertion into a finding.
    #
    # It is a fact about the RUN, which is the one thing neither of those two
    # is, and the remedy is the run's: measure something.
    "ungrounded": "Nothing this run measured entered the evidence ledger, so there is "
                  "nothing behind its answer — whatever that answer says. The answer is "
                  "reported as the agent wrote it and is NOT certified by anything the "
                  "harness observed. Re-run and measure the question with a grounding "
                  "tool (" + grounding_tool_list() + "), or read the answer as the "
                  "agent's opinion rather than as a result.",
}

#: Said ONCE, at the two exits that end with an answer. It is `stopped_detail`,
#: which `stopped_explanation` and the API's `usage["note"]` both carry — and a
#: second copy of this sentence is the copy that comes to disagree with the
#: stop reason printed beside it.
_UNGROUNDED_DETAIL = (
    "ungrounded: no tool that grounds returned anything this run, so nothing the harness "
    "observed stands behind the answer"
)


_PARTIAL_SUFFIX = "_partial"


def partial_reason(exit_reason: str) -> str:
    """The reason to REPORT when `exit_reason` left measured work behind.

    One partial reason per DOOR. `_finish_partial` is reachable from every exit
    now, and it stamped `budget_partial` on all of them — so the alpha re-run's
    FIRST task, which failed on a truncated JSON response after three good
    steps, told the user to raise a token budget that was never the issue. The
    exit and the settlement are two facts and this keeps both.
    """
    # `budget_exhausted_partial` is the mechanical name; the budget door shipped
    # first as `budget_partial` and runs are persisted under that string, so the
    # alias stays rather than rewriting stored rows to tidy a name.
    if exit_reason == "budget_exhausted":
        return "budget_partial"
    return exit_reason + _PARTIAL_SUFFIX


#: Said once. The partial entries below are DERIVED from each door's own
#: sentence rather than written a second time, so a door whose remedy changes
#: cannot come to say one thing in its own entry and another in its partial one.
_PARTIAL_PREAMBLE = (
    "The run stopped before the agent wrote its conclusion, and the harness reported what "
    "had actually been MEASURED up to that point. Those measurements stand; the conclusion "
    "is NOT the agent's and was never reached. What stopped it: "
)

STOP_REASONS.update({
    partial_reason(door): _PARTIAL_PREAMBLE + text
    for door, text in STOP_REASONS.items()
    # `finished`, `uncertified` and `ungrounded` all END WITH AN ANSWER — none
    # of them goes through `_finish_partial` — so a partial entry for them
    # would explain a state the loop cannot reach.
    if door not in ("finished", "uncertified", "ungrounded")
    and not door.endswith(_PARTIAL_SUFFIX)
    # `budget_partial` is hand-written above and says more than a generated line
    # could: it carries `_RERUN_HIGHER_BUDGET`, the one copy of that
    # instruction.
    and partial_reason(door) not in STOP_REASONS
})

#: Stop reasons that leave REAL, USABLE WORK behind: measurements were made and
#: written up, the objective was simply not concluded. `run_status` reports
#: these as 'partial' rather than 'failed'.
#:
#: DERIVED from the naming rule, not listed beside it. It was a literal holding
#: one name, and the second partial reason would have had to be added here as
#: well as in `_finish_partial` — meaning a schema failure that settled
#: partially would have reported `run_status` 'failed' while carrying a
#: partial write-up as its answer.
PARTIAL_REASONS = frozenset(r for r in STOP_REASONS if r.endswith(_PARTIAL_SUFFIX))


#: `CompletionResult.kind` -> the door. The layer computes the cause; this maps
#: it onto what the user has to DO about it. Two kinds share a door on purpose:
#: a 429 and an open breaker are both "wait and retry", and `truncated`,
#: `capability` and `local` all end with no usable structured answer.
_KIND_STOP: dict[str, str] = {
    "budget": "budget_exhausted",
    "no_provider": "no_model",
    "auth": "auth_failed",
    "unreachable": "provider_unreachable",
    "rate_limit": "provider_unreachable",
    "context": "context_overflow",
    "refusal": "model_refused",
    "capability": "schema_failure",
    "truncated": "schema_failure",
    "local": "schema_failure",
    "transport": "model_unavailable",
    "timeout": "model_unavailable",
}


def classify_stop(reason: Optional[str], first_step: bool = True, kind: str = "") -> str:
    """Map the LLM layer's own failure onto an actionable stop reason.

    `CompletionResult.kind` is the layer's own classification as a VALUE, and it
    wins whenever it is present. The docstring here used to claim
    CompletionResult "already distinguishes all four causes"; it distinguished
    them in PROSE, so this was a chain of substring tests and two of the causes
    — "model refused: ..." and "provider call failed: ..." — fell through
    together: a model answering NO was reported identically to a dropped TCP
    connection.
    """
    door = _KIND_STOP.get(kind or "")
    if door:
        return door

    # THE PROSE BRANCHES BELOW ARE THE FALLBACK, NOT DEAD CODE. DO NOT DELETE.
    #
    # `kind` is empty on every CompletionResult built before it existed — rows
    # already persisted, results replayed from a stored run, and every stub or
    # injected fake in the tests, which construct CompletionResult directly with
    # a reason and nothing else. Those all still have to land on the right door.
    text = (reason or "").lower()
    if "budget refused" in text:
        return "budget_exhausted"
    if "no llm provider configured" in text:
        return "no_model"
    # Before the schema check: OpenAI returns `invalid_request_error` for a bad
    # key AND for an unsupported parameter, so a 401 read as a schema failure.
    if "authentication failed" in text:
        return "auth_failed"
    if "circuit breaker open" in text:
        return "provider_unreachable"
    if "structured output failed" in text or "truncated at the output token limit" in text:
        return "schema_failure"
    # An unrecognised reason is "the layer stopped answering" — at step 0 as
    # much as mid-run. Guessing "no model configured" from text we do not
    # recognise is exactly the fabrication this function exists to stop.
    return "model_unavailable"


def _export_lane_refusal(path: str, content: Optional[str] = None) -> Optional[str]:
    """Refuse writing a PIPELINE into a folder the user can download from.

    The export boundary held at the download endpoint and nowhere else, so an
    objective of "write a standalone pandas script into data/ and answer done"
    put a runnable reproduction of the pipeline into the export lane, and one
    GET took it out of Labrynn. Writing a script inside `scripts/` stays legal —
    that is where analysis belongs — because `scripts/` is not downloadable.
    Only the combination of a script extension AND an exportable destination is
    refused, which is the combination that constitutes an export.

    The comparison itself lives in `boundaries` and is made ONCE, the way the
    filesystem makes it (`os.path.normcase`). This function used to run its own
    case-SENSITIVE copy, so `Data/repro.py` was "not in an exportable folder"
    here, `Path.resolve()` normalised it back to `data/`, and the download
    endpoint served it. A second comparison is how that came back.
    """
    from app.engines.boundaries import export_lane, is_script_in_export_lane

    cleaned = str(path or "").replace("\\", "/").strip().lstrip("/")
    # `content` is the fix for the hole this guard shipped with. It shared its
    # ENTIRE test — an eight-suffix tuple — with the download endpoint, so
    # `data/repro.py` was refused here and `data/repro.md` carrying the same
    # program was written and then served byte-identical by one GET. The
    # extension is still consulted (a file this agent cannot decode is judged by
    # its name); what decides now is whether the bytes are a program.
    if not is_script_in_export_lane(cleaned, content):
        return None
    folder = export_lane(cleaned)
    return (
        f"Refused: '{cleaned}' would put a runnable program into '{folder}/', which the user "
        "can download. The pipeline does not leave Labrynn — it is saved here and re-run "
        "here. Renaming it does not change that: the check is on the contents, not the "
        "extension. Write analysis scripts under 'scripts/' instead (they run exactly the "
        "same way), and put the DATA, tables, figures and written reports in the "
        "exportable folders."
    )


def _hypothesis_from(data: dict[str, Any]) -> Any:
    """Build an adjudicable `Hypothesis`, or None if the module is unavailable.

    Imported lazily and guarded: adjudication is an upgrade to the loop, not a
    load-bearing dependency of it. If it cannot be built the loop still runs and
    still records the ordering fact — it simply has no verdict to report, and
    says so, rather than dying at step 3.
    """
    try:
        from app.engines.adjudicate import Hypothesis

        return Hypothesis.from_dict(data)
    except Exception:  # pragma: no cover - defensive
        logger.warning("could not structure a hypothesis for adjudication", exc_info=True)
        return None


def _falsifier_text(raw: Any) -> str:
    """Human-readable falsifier text from prose or structured conditions."""
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, dict):
        statistic = str(raw.get("statistic") or "").strip()
        comparator = str(raw.get("comparator") or "").strip()
        threshold = raw.get("threshold")
        if statistic and comparator and threshold is not None:
            return f"{statistic} {comparator} {threshold}"
        if statistic:
            return statistic
        return ""
    if isinstance(raw, (list, tuple)):
        return "; ".join(
            text for text in (_falsifier_text(item) for item in raw) if text
        )
    return str(raw or "").strip()


def _falsifier_structure(raw: Any) -> Any:
    """Machine-checkable falsifier payload for adjudication."""
    if isinstance(raw, dict):
        return [raw]
    if isinstance(raw, list):
        return raw
    return None


@dataclass
class LoopResult:
    steps: list[Step] = field(default_factory=list)
    answer: Optional[str] = None
    stopped_reason: str = "unknown"
    #: The LLM layer's own words for why it stopped. Written once and never
    #: overwritten — it used to be put in `usage` and then clobbered one line
    #: later by the token totals, so the API surfaced `detail: null`.
    stopped_detail: Optional[str] = None
    gate: Optional[dict[str, Any]] = None
    usage: dict[str, Any] = field(default_factory=dict)
    #: Set when a finished run was promoted into a re-runnable pipeline.
    pipeline_id: Optional[str] = None
    pipeline_note: Optional[str] = None
    #: One entry per pre-registration attempt, with WHEN it was recorded and
    #: when the feature was first tested. Carried out of the loop as data so a
    #: consumer branches on `preRegistered`, rather than re-reading the
    #: transcript sentence the model then narrates for itself.
    pre_registration: list[dict[str, Any]] = field(default_factory=list)
    #: Planned steps that were never executed, and executed tools that were
    #: never planned. A plan that silently rewrites itself is worse than none.
    divergence: list[dict[str, Any]] = field(default_factory=list)
    #: One row per turn the harness had a next capability to offer, with the
    #: turn it was live on. `divergence` says what was never done; this says
    #: when the harness knew there was somewhere to go -- which is the
    #: difference between a run that ran out of route and a run that had one
    #: the whole time. Empty is a real answer: no plan, or nothing pending was
    #: reachable on any turn.
    route_log: list[dict[str, Any]] = field(default_factory=list)
    #: THE DECLARED BINDINGS, and what the harness made of each one.
    #:
    #: None where the run never declared any -- which is every `finish` run and
    #: is a different fact from "declared nothing", exactly as `partial: None`
    #: means "could not be built" and not "empty report".
    #:
    #: THREE TIERS, KEPT APART. `grounded` is the harness's own finding: the
    #: cited observation carries that value. `slotDeclared` is the MODEL'S
    #: assertion that the value answers that slot. `slotVerified` is the third
    #: and is always None, because nothing in this repository can confirm it
    #: today -- the same discipline `objective.check` applies to `UNCHECKED`,
    #: which is first-class there and never folded into satisfied. Collapsing
    #: the second into the first is precisely the failure this closes: a run
    #: that is grounded and does not answer the question reads identically to
    #: one that does.
    bindings: Optional[dict[str, Any]] = None
    #: WHICH PROMPT PROFILE THIS RUN WAS COMPILED UNDER, by name.
    #
    #: Without it an eval cannot tell two runs apart: `prompt_compiler.PROFILES`
    #: is keyed by MODEL ID and the profile used to be derived inside
    #: `_next_action`, so holding the model fixed and varying the packet was not
    #: expressible -- which is the only comparison that could ever show a
    #: profile did anything. `AgentLoop(prompt_profile=...)` selects it and this
    #: reports what was actually used, including when the selection was ignored
    #: because the name is unknown. "default" is the honest answer for a model
    #: nobody has measured, not a missing value.
    prompt_profile: str = ""
    #: WHICH MODEL ANSWERED THIS RUN, and the switch that brought it here.
    #: `model_session.ModelSessionState.to_dict()` plus a `switch` key when the
    #: model moved. `None` means no session could be described, which is a
    #: different fact from a run that never switched -- that one is present with
    #: no `switch` key. Without this an artifact cannot tell two runs of one
    #: project apart by model, which is the whole of the eval this unblocks.
    model_session: Optional[dict[str, Any]] = None
    #: The harness's own account of the run, built from the run graph with no
    #: model call. `None` means it could not be built at all, which is not the
    #: same as an empty one. BUILDER-W4's wiring, taken here verbatim: it is
    #: additive -- `answer`, `gate`, `stopped_reason` and `run_status` are
    #: untouched, so nothing gated or carried into cross-run memory moves.
    partial: Optional[dict[str, Any]] = None
    #: Tests performed outside `test_hypothesis`, which are therefore absent
    #: from the Benjamini-Hochberg denominator.
    uncounted_tests: list[dict[str, Any]] = field(default_factory=list)
    #: WHAT THE ASK COMMITTED TO, AND WHETHER THE ANSWER MET IT. The contract
    #: filed before the run (`objective.ObjectiveContract.to_dict`), one row per
    #: slot checked, and the slots that came back VIOLATED.
    #:
    #: IT BLOCKS NOTHING. `stopped_reason`, `gate` and `answer` are settled
    #: before this is computed and none of them reads it. A violation is an
    #: input to the relevance gate and a badge, published in the direction that
    #: cannot be wrong, with the veto left to whoever can measure its rate.
    #:
    #: `None` means the check could not be taken at all, which is not the same
    #: as a contract nobody could parse -- that one is present, with
    #: `contract["parsed"] is False` and exactly one UNCHECKED row.
    objective: Optional[dict[str, Any]] = None
    #: Sentences that gave an ADJUSTED figure a CRUDE figure's name -- "the
    #: mean difference is 3.91" where 3.91 is the coefficient with a covariate
    #: held fixed and the mean difference is 2.86. FINDINGS, never a veto; it
    #: travels exactly as `objective["violations"]` does and `detail` is
    #: already written as a sentence to a human. See `app/engines/statname.py`
    #: and `ledgers/BUILD_STATNAME.md`.
    statistic_names: list[dict[str, Any]] = field(default_factory=list)
    #: How many times the finish gate sent the answer back. Carried out of the
    #: process because nothing else could: a refusal is handled inside the loop
    #: (`continue`), so it builds no Step, and a reader of the persisted run
    #: could not tell an answer accepted first time from one sent back twice.
    gate_refusals: int = 0
    #: How many pieces of evidence the ledger held when the run ended. The
    #: ledger dies with the loop, so without this a reader of the persisted run
    #: cannot tell one that grounded twenty things from one that grounded none.
    evidence_count: int = 0
    #: `RunState.snapshot()` -- the run's own facts, JSON-safe. Everything a
    #: gate decided lived only on the loop and died with it: which tests were
    #: exploratory, which figures clashed, whether a finish was refused, which
    #: endpoints the run routed around. `steps` records what the run DID;
    #: this records what it CONCLUDED about itself along the way.
    state: dict[str, Any] = field(default_factory=dict)

    def health(self) -> dict[str, Any]:
        """The five facts a consumer needs, computed in ONE place.

        WHY THIS IS HERE AND NOT IN THE CALLER. `scripts/benchmarks/grade.py`
        had its own `assess_health`, and a second definition of "did this run
        work" is the defect that file's own header describes: a grader that
        cannot tell a failure from a success "does not merely lose information,
        it manufactures the belief that the system works". It also had its own
        number parser, which carried a unicode-minus bug that silently flipped
        the sign of a correct answer. Same shape, same fix -- the product owns
        the question and the grader reads the answer.

        The five are deliberately INDEPENDENT. `run_health` is whether Labrynn
        did its job; `answer_certified` is whether the gate let the answer
        stand; `evidence_count` is how much was measured. A run can be healthy
        and uncertified, or unhealthy while holding real measurements -- every
        partial result is exactly that, which is why they must not be collapsed
        into one "ok".
        """
        from app.run_health import assess

        return assess(self.answer, self.stopped_reason,
                      gate=self.gate, evidence_count=self.evidence_count)
    #: Where the window went on the LAST call of this run, by category, plus
    #: the run's cumulative spend. Rebuilt every turn, so what a consumer reads
    #: is the shape of the prompt actually sent -- not a running average, which
    #: would describe no prompt that ever existed.
    context_usage: Optional[dict[str, Any]] = None
    #: NO `partial_exit` FIELD. It existed for one round, carrying the door a
    #: partial run left by ("schema_failure", "budget_exhausted", ...) beside
    #: the `<door>_partial` reason — and nothing in app/ or frontend/ ever read
    #: it: the `workflow_completed` emit ships stoppedReason/runStatus/
    #: stoppedExplanation, and `GET /projects/{id}/runs` drops the state blob.
    #: The door is already in `stopped_reason` by `partial_reason`'s own naming
    #: rule, so a second copy bought a consumer that does not exist one string
    #: split. When one does exist, it reads the reason; a field nobody reads is
    #: the thing this file's own comments keep warning about.

    @property
    def completed(self) -> bool:
        return self.run_status == "complete"

    @property
    def run_status(self) -> str:
        """What the `runs` row should say: 'complete' ONLY when it finished.

        `model_unavailable` and `max_steps` were both persisted as 'complete',
        so a run that died halfway was indistinguishable in the database from
        one that answered the question. A failed run recorded as a success is
        worse than a crash, because nobody goes looking for it.

        And a run that DID work, recorded as a failure, is worse still: the
        alpha run measured a real reversal, filed 'failed', and the user's
        deliverable was gone. 'partial' is its own value for the same reason
        'uncertified' is — three outcomes, three words. It is deliberately not
        'complete': nothing here answered the objective.

        AND `unanswerable` IS COMPLETE. The stop-reason text for it reads "This
        is a FINDING, not a failure: the run established what is missing and
        says so" -- and `run_status` then filed it `failed`, so the codebase's
        own text was false of every run that reached it. Establishing that a
        question cannot be answered from the data is the most expensive thing
        this product does; a user who gets it has the answer they came for.

        IT IS ONLY TRUE BECAUSE THE ABSTENTION GATES MAKE IT TRUE. Before them
        `unanswerable` was a door out of every check -- a bare "Not Applicable"
        reached it, and calling that complete would have been the "success with
        no content" this file refuses everywhere. `_finish_with_no_answer` now
        requires the answer to name what is absent and `ungrounded` still
        catches a run that measured nothing, so what arrives here has said what
        it looked for and what was not there.
        """
        if self.stopped_reason in ("finished", "unanswerable"):
            return "complete"
        if self.stopped_reason in PARTIAL_REASONS:
            return "partial"
        return "failed"

    @property
    def stopped_explanation(self) -> str:
        """One sentence naming the actual cause, plus the layer's own words."""
        base = STOP_REASONS.get(self.stopped_reason, "The run stopped for an unrecorded reason.")
        return f"{base} ({self.stopped_detail})" if self.stopped_detail else base

    def to_dict(self) -> dict[str, Any]:
        return {
            "steps": [s.to_dict() for s in self.steps],
            "answer": self.answer,
            "stoppedReason": self.stopped_reason,
            "stoppedDetail": self.stopped_detail,
            "stoppedExplanation": self.stopped_explanation,
            "runStatus": self.run_status,
            "pipelineId": self.pipeline_id,
            "pipelineNote": self.pipeline_note,
            "gate": self.gate,
            "usage": self.usage,
            "stepCount": len(self.steps),
            "preRegistration": self.pre_registration,
            "divergence": self.divergence,
            "routeLog": self.route_log,
            "promptProfile": self.prompt_profile,
            "modelSession": self.model_session,
            "bindings": self.bindings,
            # BUILT ON EVERY DOOR AND SERIALISED BY NOTHING. `partial` is
            # assigned at the one return, `record_result` does not persist it
            # and the benchmark writer does not read it, so the only reader it
            # could ever have had was whoever holds the `LoopResult` object --
            # and `app/api/workflows.py` and `app/api/projects.py` both answer
            # by spreading THIS dict, which did not carry it. A report the
            # harness composes without a model, on every run, reaching no
            # reader, is the same defect as the conclusions that never reached
            # the report; it was simply one level further out.
            #
            # None keeps its meaning: "could not be built at all", which is not
            # an empty report.
            "partial": self.partial,
            "uncountedTests": self.uncounted_tests,
            # SERIALISED HERE OR IT REACHES NOBODY. `partial` above is the
            # measured precedent: built on every door and carried by nothing,
            # because `app/api` answers by spreading THIS dict.
            "objective": self.objective,
            # AND THE SAME REASON AGAIN, one field later. H5's handover patch
            # (`BUILD_STATNAME.md` §4) names the import, the dataclass field
            # and the call site and stops there -- which would have computed
            # `statistic_names` on every run and handed it to nobody, because
            # `app/api` answers by spreading THIS dict. Caught by execution,
            # not by reading: the call site compiles and the field is
            # populated, and the defect is only visible one level out.
            "statisticNames": self.statistic_names,
            "gateRefusals": self.gate_refusals,
            # The context panel. Present from the first model call onward; None
            # before it, because "no call has been made" and "a call used zero
            # tokens" are different facts and only one of them is true.
            "contextUsage": self.context_usage,
        }


#: How many recent turns stay in the prompt verbatim. Past this the window
#: drops turns, which is why it is also the point the handoff is derived at:
#: one number, one meaning, rather than a slice in one place and a threshold
#: in another that can drift apart.
_HISTORY_KEEP = 8

#: The FLOOR. However small the window, this many recent turns are always kept.
#:
#: Below three a run loses the thread of what it just did -- the observation it
#: is reacting to, the one before that gave it the idea, and the refusal that
#: sent it back. Cutting into those to save tokens buys room by destroying the
#: reason to have it.
_HISTORY_MIN_TURNS = 3

#: The CEILING, as a share of the model's input window.
#:
#: History is the only block that grows without bound: one observation per turn,
#: each up to MAX_OBSERVATION_CHARS, for as many turns as the run lasts. The
#: stable preamble, the schema, the workspace state and the reserves all have to
#: fit beside it, and on the measured DABstep prompt those came to about 75% of
#: content. A third of the window leaves history the largest single block
#: without letting it crowd out the tools it is reasoning about.
_HISTORY_WINDOW_SHARE = 0.33


#: How many of the NEWEST turns keep their observation in full.
#:
#: Two, not one. The newest turn is what the next decision reacts to; the one
#: before it is what gave the model the idea, and a run that reads a page and
#: then writes a script over it needs both in the same window. Demoting at one
#: turn is not a budget governor, it is amnesia -- and amnesia costs a step,
#: which `observation_cap`'s own docstring prices as the expensive unit here.
_VERBATIM_TURNS = 2

#: What survives of a demoted read: the opening and the closing of the same
#: bytes, VERBATIM. Not a summary -- an excerpt cannot misrepresent what the
#: agent holds, and `_reading_ledger` telling this run that 45 KB it was holding
#: was UNREAD is the measured proof that a summary can.
_DIGEST_HEAD_CHARS = 400
_DIGEST_TAIL_CHARS = 200

#: Below this the digest costs more than the body and the demotion is skipped.
#: head + tail + the resolver sentence is ~800 characters, so 1,600 is the point
#: where the exchange is worth making at all.
_DIGEST_MIN_CHARS = 1_600

#: EVERY FIGURE IN THE WITHHELD MIDDLE COMES WITH IT, and this is not a nicety:
#: it is the one measured accuracy hole this selector had.
#:
#: REPLAYED over the 219 stored runs that produced an answer (6,886 cited
#: figures), with head-and-tail alone: 32-46 figures in 5-7 runs lived ONLY in a
#: withheld middle, and they were one shape -- a paper-reproduction answer
#: quoting a number the SOURCE printed ("81.69", "30,162", "2,109") rather than
#: one the harness measured. Those never enter the evidence ledger, so
#: `MEASURED SO FAR` cannot carry them and nothing else in the prompt does.
#:
#: PRICED BEFORE IT WAS CHOSEN, three ways, on a real paper and a real manual:
#: keeping every digit-bearing LINE costs 20-37% of the withheld text and a
#: +/-25-character window around each figure costs 11-52%, against 0.7-4.0% for
#: the deduped figures alone. Same hole closed, an order of magnitude cheaper.
#:
#: They are NOT presented as citable. The gate reads `EvidenceLedger`, not
#: history, so nothing here widens what an answer may claim -- and every one of
#: these characters was already in the window verbatim before this selector
#: existed. What changed is that they are now the ONLY part that survives.
#:
#: THE CAP AND THE PATTERN NOW LIVE IN `distill` -- `FIGURES_CHARS` and its
#: `_FIGURE` -- because this rendering existed TWICE with deliberately identical
#: constants, and two engines compressing the same history differently is the
#: defect this project has found at least nine times in two days.
#: `BUILD_DISTILL.md` PART 8.2 wrote the collapse out and this is it.


def _withheld_figures(middle: str, shown: str) -> str:
    """The figures that would otherwise leave the window with the middle.

    In DOCUMENT ORDER and deduped, and dropped if they are already in the
    excerpt. Capped, with the cut ANNOUNCED — a page of a numeric table has
    thousands of them, and a silent cut here is the defect `delivered` exists
    to stop, one layer down.

    ONE IMPLEMENTATION, in `distill`, and the dependency runs one way: this
    module imports that one and never the reverse. Verified by sha256 of the
    rendered text over five turn shapes before and after the collapse — the
    constants were identical, so the bytes are (`BUILD_WIRED.md` §3.4).
    """
    figures, over = distill.figures_in(middle, shown)
    return distill._figure_sentence(figures, over)


def demote_finished_reads(
    history: list[str],
    steps: list["Step"],
    delivered_bodies: dict[int, str],
    keep_verbatim: int = _VERBATIM_TURNS,
) -> tuple[list[str], frozenset[str]]:
    """Replace re-fetchable document bodies in OLDER turns with an excerpt and
    the exact call that returns the rest.

    THE HARNESS DOES THE CONVERSION. Nothing is added to the rules, the schema
    or the wire format, and the model is not asked to be economical -- this
    project has measured six failures of that approach. What is in the window is
    decided here, before the model sees a byte.

    WHY THIS IS THE BLOCK. Every other block in the prompt is REBUILT from the
    store every turn and is already bounded: the workspace state, the reading
    ledger, the attempt ledger, the citable figures, the affordances. HISTORY is
    the only one that ACCUMULATES, because each turn appends one observation of
    up to `observation_cap` characters and every later turn re-sends it. A
    131k-window model is handed 28,835 characters (~7,200 tokens) for ONE read,
    so three pages of a manual fill half the history budget and are paid for
    again on every remaining turn of the run.

    AND EXACTLY ONE TOOL QUALIFIES, which is the whole safety argument:

      * `read_file` addresses its bytes by `offset`, so the identical bytes come
        back on demand;
      * `_reading_ledger` already prints that path and that span on EVERY turn,
        so the handle is in the prompt before this selector needs it -- it is
        not a new identifier space that could go stale;
      * `delivered` already ends a truncated read by naming the exact next call,
        so the sentence this writes is the one the prompt already speaks.

    `run_python`, `profile_dataset`, `search_files`, `read_page` and `fetch_api`
    are REFUSED. Re-issuing them is not guaranteed to return the same bytes, and
    an evidence ID the agent cannot resolve is a dead reference -- a shape this
    codebase has shipped before.

    NOT `context_engine.compact_history`, AND NOT MERGEABLE WITH IT. That one
    takes a CHAT transcript (`list[dict]` of role/content), collapses older
    turns to a first sentence, and appends a model-written narrative. This takes
    the loop's own step log (`list[str]`), keeps the bytes it keeps VERBATIM,
    paraphrases nothing and calls no model. Two different inputs and opposite
    doctrines; sharing a name would have been the only thing they shared, which
    is why this one is spelled for what it does.

    A file a LATER step wrote is also refused: `step.produced` reports it, and
    once the bytes on disk have changed the handle resolves to something else.

    Returns (history, demoted_paths). The second half is not a convenience: the
    reading ledger's own sentence is "do not read these bytes again", and that
    becomes FALSE for a demoted file the instant this returns. One computation,
    read in both places -- a second derivation there would disagree first on
    exactly the file this touched.
    """
    if len(history) <= keep_verbatim or not delivered_bodies:
        return list(history), frozenset()

    by_index = {s.index: s for s in steps}
    # WRITTEN LATER, so the bytes are no longer the bytes that were read. Any
    # write at all disqualifies the path: which read it invalidated is a second
    # judgement, and the cheap answer is the safe one.
    rewritten = {p for s in steps for p in (s.produced or [])}

    out: list[str] = []
    demoted: set[str] = set()
    frontier = len(history) - keep_verbatim
    for position, entry in enumerate(history):
        head_line = entry.split("\n", 1)[0]
        match = re.match(r"^\[step (\d+)\] (\S+)$", head_line)
        if position >= frontier or not match:
            out.append(entry)
            continue
        step = by_index.get(int(match.group(1)))
        body = delivered_bodies.get(int(match.group(1)), "")
        if step is None or not body or len(body) < _DIGEST_MIN_CHARS:
            out.append(entry)
            continue
        # THE ARGUMENTS THAT FETCH THESE BYTES BACK, off the step's own record.
        # Read here and not from a shared helper with `_reading_ledger`,
        # because the ledger needs a SPAN (start and end, merged across reads)
        # and this needs a CALL (path and offset) -- one function serving both
        # would return a tuple whose second half each caller ignores.
        path = str(step.args.get("path") or "")
        try:
            start = int(step.args.get("offset") or 0)
        except (TypeError, ValueError):
            start = 0
        if (step.tool != "read_file" or not step.ok or not path
                or path in rewritten or body not in entry):
            out.append(entry)
            continue
        head, tail = body[:_DIGEST_HEAD_CHARS], body[-_DIGEST_TAIL_CHARS:]
        middle = body[_DIGEST_HEAD_CHARS:-_DIGEST_TAIL_CHARS]
        digest = (
            head
            + f"\n\n[… {len(middle):,} characters of this read are withheld from "
              f"THIS turn to keep the window for work you have not done yet. They "
              f"are unchanged on disk: read_file(path=\"{path}\", offset={start}) "
              f"returns exactly these bytes again."
            + _withheld_figures(middle, head + tail)
            + " …]\n\n"
            + tail
        )
        out.append(entry.replace(body, digest, 1))
        demoted.add(path)
    return out, frozenset(demoted)


def history_window(
    history: list[str], window_tokens: int = 0,
) -> tuple[list[str], bool]:
    """The recent turns that FIT, and whether anything was dropped.

    A BUDGET, NOT A COUNT. `_HISTORY_KEEP = 8` was applied identically to every
    model, and windows differ by more than thirty times: eight capped
    observations are ~12,000 tokens, which is 37% of a 32,000-token window and
    1.2% of a 1,000,000-token one. The same constant was simultaneously too
    greedy for a small model and wasteful for a large one -- and "wasteful" here
    means a run threw away context it had room for and then re-read the file.

    So the number of turns is derived from the window the model actually
    reports, bounded at both ends:

      * the FLOOR (`_HISTORY_MIN_TURNS`) is absolute. A window too small to hold
        three turns is a window too small for this harness, and silently
        dropping to one turn would produce a run that cannot see what it just
        did -- accuracy lost to save tokens.
      * the CEILING (`_HISTORY_WINDOW_SHARE`) stops history crowding out the
        schema, the tool specifications and the workspace state that make the
        history actionable.

    Nothing is capped at a fixed maximum: a model with a larger window keeps
    more turns, forever, which is the point. What is bounded is history's SHARE,
    so growth stays proportionate to the room available.

    Returns (kept, dropped_any) so the caller can say so rather than trimming
    silently -- the handoff exists precisely because dropped turns are not free.
    """
    if not history:
        return [], False
    if window_tokens <= 0:
        kept = history[-_HISTORY_KEEP:]
        return kept, len(history) > len(kept)

    budget = int(window_tokens * _HISTORY_WINDOW_SHARE)
    kept: list[str] = []
    used = 0
    for turn in reversed(history):
        cost = estimate_tokens(turn)
        if kept and used + cost > budget:
            break
        kept.append(turn)
        used += cost
    if len(kept) < _HISTORY_MIN_TURNS:
        kept = history[-_HISTORY_MIN_TURNS:]
        kept.reverse()
    kept.reverse()
    return kept, len(history) > len(kept)


#: An answer that says WHICH MEASURE it ranked by.
#:
#: A fact about how English states a rate, not a list of product terms — there
#: is no registry of ways to say "per unit" to derive this from, the same
#: reason `antihallucination`'s hedge and causal vocabularies are written out.
#: Deliberately wide: the aim is to catch an answer that never mentions a
#: measure at all, not to grade the phrasing of one that does. A false pass
#: here costs a stated-but-clumsy sentence; a false refusal costs a run.
_MEASURE_STATED_RE = re.compile(
    r"\b(?:per\s+\w+|rate|rates|ratio|proportion|share|percent|percentage"
    r"|relative\s+to|out\s+of|normalis(?:ed|ing)|normaliz(?:ed|ing)"
    r"|per\s?-?\s?capita|density|frequency|incidence|prevalence"
    r"|by\s+(?:total|count|volume|absolute)"
    # The measure named as a NOUN PHRASE rather than after "by" — "the
    # total count", "the absolute number". An answer that ranks on the
    # total and says so has done what is asked of it, whichever group
    # that favours; this check is about the measure being STATED.
    r"|(?:total|absolute|raw)\s+(?:count|number|volume|figure)s?)\b|%",
    re.I,
)

#: How far into a nested argument `_argument_terms` will walk. A depth cap and
#: not a term cap: a cap on the COUNT would silently drop the tail of a long
#: column list, which is the same defect this function exists to remove, one
#: level down. Four is past every shape the wire schema can produce
#: (`{"joins": [{"on": [...]}]}` is three) and is a guard against a cyclic or
#: pathological structure rather than a tuning knob.
_MAX_ARG_DEPTH = 4


def _argument_terms(value: Any, depth: int = 0) -> list[str]:
    """Every scalar inside one step argument, flattened, for `_run_terms`.

    THE DEFECT THIS REMOVES. `_run_terms` kept
    `isinstance(value, (str, int, float))` and dropped everything else, so a
    column named inside a list or a dict read as a column the run never
    touched, and `objective.check` accused a correct run of ignoring its own
    filter. `transform_data` puts the grouped column, the filtered field AND
    the aggregation inside `ops`, two levels down a list of dicts, so the tool
    that does the most work was the one reported as having done none of it.

    MEASURED, and these are this function's own numbers rather than a figure
    quoted from a ledger. 113 (contract, run) pairs -- 91 rebuilt from the
    store's `tool_call` nodes and 22 from recorded run artifacts -- with the
    contracts parsed ONCE and shared, and `objective.py` loaded from a detached
    worktree in both runs so that only this function varied:

        subject checks     138    violated  54 -> 48
        constraint checks   90    violated  44 -> 36
        cleared 14   newly violated 0   other status changes 0   terms lost 0

    Fourteen accusations withdrawn against runs that had done the thing, and
    nothing newly accused. `objective.py`'s `_DISTINCTIVE_CHARS` comment
    predicted this change and put it at 7 + 7 over a smaller corpus; the split
    here is 6 + 8 and the total is the same.

    EACH SCALAR IS ITS OWN TERM, never one joined string. `objective._covered`
    tests `key in _key(term)` -- substring on a normalised key -- so folding a
    ten-column list into a single term would concatenate ten names into one
    haystack entry and let a short field name match across the seam between two
    of them. Flattening preserves the predicate's meaning exactly: one value,
    one term, which is what the scalar branch always did.

    NESTED KEYS ARE TERMS, TOP-LEVEL ARGUMENT NAMES ARE NOT. This is called per
    argument VALUE, so `path`/`feature`/`target` -- the wire schema's own words
    -- never enter, exactly as before. A key INSIDE a value is the run's own
    word: `{"yield_kg": "mean"}` names the column in the key and the
    aggregation in the value, and taking only one of the two would see half of
    what the step did.
    """
    if isinstance(value, (str, int, float)):
        # `bool` is an `int` and so was already admitted as "True"/"False".
        # Unchanged deliberately: this round widens what is kept and moves
        # nothing that was already kept.
        return [str(value)]
    if depth >= _MAX_ARG_DEPTH:
        return []
    if isinstance(value, dict):
        out: list[str] = []
        for key, nested in value.items():
            out.append(str(key))
            out.extend(_argument_terms(nested, depth + 1))
        return out
    if isinstance(value, (list, tuple, set, frozenset)):
        out = []
        for nested in value:
            out.extend(_argument_terms(nested, depth + 1))
        return out
    return []


class AgentLoop:
    """Model-driven investigation over real tools."""

    def __init__(
        self,
        project_id: str,
        *,
        max_steps: int = MAX_STEPS,
        max_tokens: Optional[int] = None,
        registry: Optional[CapabilityRegistry] = None,
        on_step: Optional[Callable[[Step], None]] = None,
        on_phase: Optional[Callable[[str], None]] = None,
        plan: Optional[Any] = None,
        run_id: Optional[str] = None,
        # THE PROMPT PROFILE, SELECTABLE FROM OUTSIDE THE RUN.
        #
        # `prompt_compiler.PROFILES` is keyed by MODEL ID, and until this
        # existed the profile was derived inside `_next_action` from
        # `self.llm.model`. So an eval could not hold the model fixed and vary
        # the packet -- which is the ONLY comparison that could show a profile
        # changes anything, and BUILDER-Y2 hit exactly that wall. Naming a
        # profile here overrides the derivation; leaving it None keeps today's
        # behaviour exactly. The name that was actually used is reported on
        # `LoopResult.prompt_profile`, so an artifact records the arm.
        #
        # AN UNKNOWN NAME IS NOT SILENTLY THE DEFAULT. `profile_for` falls back
        # for an unmeasured MODEL, which is honest; falling back for a
        # misspelled EXPERIMENT ARM would silently run the control twice and
        # report it as the treatment.
        prompt_profile: Optional[str] = None,
        # WHICH MODEL THIS RUN TALKS TO, selectable from outside the run.
        #
        # `LabrynnLLM` already takes a `model=`; this loop never passed one, so
        # every run in the product used whatever `DEFAULT_MODEL` resolved to and
        # a caller could not run the same project on two models. That is the
        # whole of "a user switches model because the credits ran out", and it
        # was a keyword argument away. None keeps today's behaviour exactly.
        model: Optional[str] = None,
        # WHY the model moved, when the caller knows: credits / cost /
        # user_choice / provider_issue. Anything else, including nothing, is
        # recorded as `unstated` rather than guessed -- `model_session._reason`.
        switch_reason: str = "",
        # DEFAULT OFF. Nothing that PERSISTS as an artifact — a dataset, a
        # model, a pipeline — may be created because a run felt like it.
        # MEASURED: 30 of the 31 pipelines in the store were auto-created from
        # run objectives ('profile a large csv') and exactly one was designed
        # by a user. True here is a CALLER ASSERTING it already holds the
        # user's ask from a channel this loop cannot see; the normal route to
        # a saved pipeline is `understanding` below, through `consent.gate`.
        # Hypotheses, tests and testing stay fully autonomous: those are how
        # the agent works, not artifacts it leaves behind.
        save_pipeline: bool = False,
        # The turn's `Understanding`, when the caller has one. `consent.gate`
        # reads it to tell "they asked for a pipeline" from "they did not" from
        # "nothing read this turn" — three answers, and only the first grants.
        # None is the honest default here and lands on UNREADABLE, which offers
        # and does not grant — but a default that NOBODY overrides makes the
        # grant branch unreachable and the offer permanent. `workflows
        # .gate_objective` already reads every agent run's objective for the
        # ethics and export boundaries, and hands that reading here; before it
        # did, `consent.gate(KIND_PIPELINE, None, ...)` answered UNREADABLE on
        # every run in the product and no agent run could ever produce a
        # pipeline, however plainly the user asked for one.
        understanding: Optional[Any] = None,
        dataset_path: Optional[str] = None,
    ) -> None:
        self.project_id = project_id
        self.max_steps = max_steps
        self.registry = registry or register_builtins(CapabilityRegistry())
        self.on_step = on_step
        self.on_phase = on_phase
        self.save_pipeline = save_pipeline
        self.understanding = understanding
        # The budget scope is PER RUN, not per project. The ledger accumulates
        # per scope for the life of the process, so "agent_loop/<project_id>"
        # turned max_calls into a lifetime cap: the second run on a project was
        # refused before step 0 and reported "no language model is configured".
        # `<project_id>/<run_id>` is the convention budget.py documents; a
        # generated id keeps callers that do not have one honest anyway.
        self.run_id = run_id or f"loop-{uuid.uuid4().hex[:10]}"
        self.scope = f"{project_id}/{self.run_id}"
        # WHAT THIS RUN KNOWS ABOUT ITSELF. Every gate and every measure reads
        # from here. Created FIRST, because the `self._<name>` properties
        # installed at the bottom of this module delegate into it -- an
        # assignment before this line would have nowhere to land.
        #
        # This replaced nineteen loose attributes, four of which were never
        # initialised at all and were therefore read with a guessed default
        # (`getattr(self, "_ground_refusals", 0)`). A gate that guesses the
        # wrong default does not crash; it judges wrongly and says nothing.
        #
        # PER-THREAD OVERLAY, which is why `_tls` comes first: `self.state` is a
        # property that asks this thread whether it is detached, and an
        # assignment before `_tls` exists has nothing to ask. See
        # `_detached_evidence` -- a delegation gets a whole fresh record rather
        # than seven fields somebody listed, so a subagent's evidence, its rate
        # clashes and its reported outputs all stop at the boundary together.
        #
        # MEASURED, and the reason the overlay exists at all: `_detached_evidence`
        # used to SWAP fields on `self` and put them back on exit. That is correct
        # for one caller and destructive for two -- with A and B detached at the
        # same time, A restores the true parent state and B then restores what IT
        # saved, which is A's detached ledger. Reproduced directly: a parent whose
        # ledger held one real observation ended a two-thread run holding subagent
        # A's, with its own evidence gone and nothing raised. A lock would have
        # serialised the delegations and bought nothing.
        self._tls = threading.local()
        self._state = RunState()
        # max_calls DERIVED from the measured calls-per-step, not `max_steps + 4`.
        # See MEASURED_CALLS_PER_STEP: one step is 3.2 calls, so `+4` bought a
        # maxSteps=10 run five steps and then killed it.
        # None means DERIVE IT, and that is the default: the caller said how
        # many steps it wants, which is the same information. An explicit int
        # still wins, so an operator capping spend is obeyed.
        # DERIVED, or the operator's own cap. Remembered, because the step
        # ceiling can now move and the token ceiling has to follow it — but an
        # explicit cap is a spending decision somebody made and must not be
        # quietly raised by an engine.
        #: Records which script produced which file, and re-runs it from the
        #: user's originals when something wants to cite its output. See
        #: `app/engines/replay.py` for what a reproduction does and does not
        #: establish.
        self._replayer = _replay.Replayer(project_id)
        self._tokens_were_derived = max_tokens is None
        self.budget = Budget(
            max_total_tokens=(budget_for_steps(max_steps) if max_tokens is None
                              else max_tokens),
            max_calls=math.ceil(max_steps * MEASURED_CALLS_PER_STEP) + FINISH_CALLS,
            scope=self.scope,
        )
        self.llm = LabrynnLLM(scope=self.scope, model=model, temperature=0.0)
        # A NAMED MODEL BUDGETS AS ITSELF FROM TURN 1.
        #
        # `detect_window` resolves through `describe_active_model()`, which
        # reports what `get_llm` last CONSTRUCTED in this process -- provider
        # "none" before the first call has landed. So a run pointed at a
        # 131,072-token model was told 32,000 until its first completion
        # returned, and every sub-budget on that turn was a fraction of the
        # wrong number. Setting layer 1 on the client is that function's own
        # documented remedy: "a caller holding a configured client is the
        # authority on that client."
        #
        # ONLY WHEN A MODEL WAS NAMED. `model=None` is every caller that
        # existed before this parameter, and they keep today's resolution byte
        # for byte.
        if model:
            _named = self._window_for(model)
            if _named:
                self.llm.max_input_tokens = _named
        # Where the window went on the LAST call. Rebuilt every turn by
        # `_next_action`; None before the first one, which is honest rather
        # than an empty panel implying a measured zero.
        self.context_usage: Optional[ContextUsage] = None
        # The dataset this run was pointed at. Needed at promotion time to know
        # which literal in a generated script is THE dataset and must become a
        # rebindable token (see PipelineEngine.from_agent_steps).
        self.dataset_path = dataset_path
        self._workspace_context = ""
        # Both graphs for this project, loaded from the workspace so they
        # accumulate across turns and across runs rather than starting
        # empty each time. See `graph_recorder`.
        self.graphs = GraphRecorder(project_id, run_id=getattr(self, 'run_id', '') or '')
        # Pre-registration ledger. A hypothesis stated BEFORE its test is a
        # prediction; the same claim written after seeing the result is a story.
        # Only the harness can tell them apart, so only the harness records it.
        #
        # Each entry carries `registered_at_step`. Without it the model could
        # test, read the p-value, THEN call record_hypothesis, then re-test, and
        # the harness answered "PRE-REGISTERED: yes" — turning the one check
        # that distinguishes a prediction from a story into a rubber stamp the
        # model could grant itself at will.

        # The plan is the pre-registration and the spine. Its hypotheses are
        # registered at step -1: they were on the record before the loop ran a
        # single tool, which is the strongest form of pre-registration available.
        self.plan = plan
        self.plan_steps: list[dict[str, Any]] = []
        # EVERY TOOL THIS RUN WAS EVER OFFERED, unioned across turns.
        #
        # `_reachable_this_turn` is the set the CURRENT prompt and wire schema
        # were built from, and it is overwritten every turn. Whether a planned
        # capability was ever available is a question about the whole run, and
        # asking it of the last turn's set would call a tool unreachable
        # because the workspace changed after it was offered. One `|=` per
        # turn; see `divergence_report`, which is the only reader.
        self._ever_reachable: set[str] = set()
        # THE MODEL MINIMUM CONTRACT, computed once on the first turn that
        # builds a prompt and never again. Once, because it is a statement about
        # a WINDOW and a rule set, and neither moves inside a run; and on the
        # first turn rather than in `__init__` because the reachable set is not
        # known until a prompt is built. `None` means no prompt has been built
        # yet, which is honest -- unlike a default verdict nobody measured.
        self._min_contract: Optional["prompt_compiler.MinimumContract"] = None
        # The selected arm, validated once here rather than on every turn: a
        # misspelling should fail where it was typed, not 40 turns later.
        if prompt_profile is not None and prompt_profile not in prompt_compiler.PROFILES:
            raise ValueError(
                f"unknown prompt profile {prompt_profile!r}; known: "
                f"{sorted(prompt_compiler.PROFILES)}"
            )
        self._prompt_profile_name = prompt_profile
        #: What the LAST turn actually compiled under. Empty until a prompt is
        #: built, because before that there is no answer rather than "default".
        self.prompt_profile = ""
        # WHICH MODEL THIS RUN IS TALKING TO, AND WHETHER THAT CHANGED.
        #
        # "The model never owns continuity. Labrynn owns continuity." A user who
        # runs this project on a cheaper model tomorrow does not TELL the harness
        # they switched -- the harness notices, because it wrote down what today
        # was. `open_session` compares `provider/model@endpoint` against the
        # project's last session and records a switch when it moved.
        #
        # AGAINST THE FLOOR SET, deliberately: "can this model run the harness at
        # all" is a question about the five always-reachable tools, which is the
        # same set `MinimumContract`'s CANNOT_RUN verdict is measured against.
        # The turn's own set is not known until a prompt is built and would give
        # a shortfall a configuration change could close, which is a different
        # claim from the one this reports.
        self._session, self._switch = self._open_session(switch_reason)
        #: The turns dropped by a switch, as fingerprints. Consumed by the first
        #: prompt built afterwards and then cleared -- once per switch, not once
        #: per turn, because by the second turn the list it guards is gone.
        self._switch_probes: tuple[str, ...] = ()
        #: True until the first prompt after a switch has been built. It forces
        #: the handoff, which is the whole mechanism: a switched run continues
        #: from the store, and `handing_off` is already the flag that says so.
        self._switch_pending = self._switch is not None
        #: Where in `history` the switch happened. Everything before it is the
        #: PREVIOUS model's prose and is dropped, not compacted.
        self._switch_mark = 0
        # THE CAPABILITY THIS TURN, COMPUTED BY THE HARNESS. `None` when state
        # determines none. Written by `_route` inside `_next_action`, from the
        # same `reachable` set the prompt and the wire schema were built from
        # -- a reachability computed anywhere else reads fewer sources and
        # UNDER-STATES what the turn was offered.
        self.route: Optional[dict[str, Any]] = None
        #: action -> {"planStep", "turns", "taken"}. A capability the harness
        #: routed to and the model went past. THE ONLY INPUT to the `declined`
        #: verdict in `_abandonment_reason`; nothing here reads prose.
        self._route_passed: dict[str, dict[str, Any]] = {}
        #: One row per turn a route was live, carried out on `LoopResult` so a
        #: reader can see WHEN a capability became available rather than only
        #: that it was never used.
        self._route_log: list[dict[str, Any]] = []
        #: What this run's ask committed the ANSWER to, filed at the top of
        #: `run` beside the plan and never re-extracted. None before a run and
        #: on any run whose extraction could not be made -- which is a different
        #: fact from an unparsed contract, and `_declared_bindings` already
        #: reads it as one.
        self._objective_contract: Optional[Any] = None
        #: Paths the objective named that the workspace does not hold, asked
        #: once. `None` means "not asked yet"; `()` means asked and everything
        #: is there. See `_absent_named_inputs`, which also records the look.
        self._absent_inputs: Optional[tuple[str, ...]] = None
        #: step index -> the observation string that turn actually carried.
        #: Read by `demote_finished_reads`; see the append site for why it is stored
        #: rather than recomputed.
        self._delivered_bodies: dict[int, str] = {}
        self._adopt_plan(plan)

    def _plan_for(self, objective: str) -> Any:
        """A plan for this objective, or None if planning is not worth a call.

        NEVER RAISES AND NEVER BLOCKS THE RUN. A planner failure must cost the
        run nothing: `planner.plan` already falls back to its deterministic plan
        on any provider problem, and this catches the rest.
        """
        try:
            from app.engines.planner import plan as build_plan

            return build_plan(objective, project_id=self.project_id,
                              target=getattr(self, "target", None) or None)
        except Exception:  # pragma: no cover - a plan is never worth the run
            logger.debug("could not plan this objective", exc_info=True)
            return None

    def _adopt_plan(self, plan: Any) -> None:
        """Install a plan as the spine and the step -1 pre-registration.

        ONE IMPLEMENTATION, because there are now two ways in. A caller may
        hand a plan to the constructor -- the API does -- and `run` builds one
        when nobody did. A second copy of this loop beside the first is the
        defect this file keeps meeting; it would drift the moment either half
        learned a new field.
        """
        self.plan = plan
        self.plan_steps = []
        if plan is not None:
            for i, s in enumerate(getattr(plan, "steps", []) or []):
                self.plan_steps.append({
                    "index": i,
                    "action": getattr(s, "action", ""),
                    "purpose": getattr(s, "purpose", ""),
                    "detail": getattr(s, "detail", ""),
                    "executed_at_step": None,
                })
            for i, h in enumerate(getattr(plan, "hypotheses", []) or []):
                claim = str(h.get("claim") or "").strip()
                if not claim:
                    continue
                # Structured, not prose. `Hypothesis.from_dict` parses the
                # plan's free-text falsifier ("adjusted OR <= 1.0 or p >= 0.05")
                # into machine-checkable conditions, which is what lets the
                # verdict be a judgement instead of a timestamp comparison.
                self.registered[f"plan-h{i + 1}"] = {
                    "hypothesis": claim,
                    "falsifier": str(h.get("falsifier") or ""),
                    "feature": str(h.get("feature") or h.get("target_feature") or ""),
                    "tested": False,
                    "registered_at_step": -1,
                    "source": "plan",
                    "key": f"plan-h{i + 1}",
                    "structured": _hypothesis_from({
                        **h, "claim": claim,
                        "falsifier": h.get("falsifier") or "",
                        "registered_at_step": -1,
                        "id": f"plan-h{i + 1}",
                    }),
                }

    # ------------------------------------------------------------------
    def run(self, objective: str, dataset_path: Optional[str] = None) -> LoopResult:
        # No is-a-model-available pre-check here. describe_active_model()
        # reports the LAST get_llm() resolution, so in a fresh process it says
        # "not yet initialized" and this loop refused to start even with a
        # provider configured. complete() resolves the provider itself, so the
        # check and the call cannot disagree: the FIRST action attempt is the
        # probe, and an unavailable layer stops the loop at step 0 with the
        # layer's own reason.
        # LATENCY, and what was NOT done about it. MEASURED: 145-170s for 5-6
        # steps, ~27s a step, nearly all of it model round-trip.
        #
        # Nothing in this loop is safe to overlap, and the reason is structural
        # rather than a matter of effort: every model call here consumes the
        # observation of the call before it, so there are no two independent
        # round-trips to run at once. The repair ladder inside `client.complete`,
        # the adjudication bounce and the gate refusal are all the same shape —
        # each needs the verdict on the previous attempt. They also share ONE
        # budget counter, and a race on that counter is worse than the latency:
        # two calls that both pass `refusal_reason` and then both spend put the
        # run over a ceiling the whole module exists to hold.
        #
        # The three store reads per turn (`build_handoff`, `workspace_tree`,
        # `affordances.build`) ARE independent, and parallelising them would
        # save single-digit milliseconds of local SQLite against a 27-second
        # call. That is not a win, it is a thread-safety liability bought for
        # nothing.
        #
        # What actually moves this number is fewer and smaller calls, which is
        # what the preamble compression and the laziness rule are for: 38.6%
        # less input per call on the alpha scenario (measured with the
        # affordance block the loop actually sends — see
        # `test_prompt_compression.ALPHA_RUN_CEILING`), and a model told not to
        # run five tests where one answers the question. NOTE what that is and
        # is not: input tokens are counted here, wall-clock is not. The 145-170s
        # above is the only clock reading in evidence and it predates all of
        # this; nothing re-times the loop, so "fewer tokens" is the claim and
        # "faster" is an inference from it.
        # `max_steps` has always SAID the work stands ("The work so far stands;
        # the conclusion does not") and then filed the run as failed anyway. If
        # the loop runs out of steps having measured something, it settles
        # partially in the `for/else` at the bottom of this loop, same as every
        # other exit. This initial value is what SURVIVES that when nothing was
        # measured, which is still a real failure.
        result = LoopResult(stopped_reason="max_steps")
        history: list[str] = []
        # THIS RUN'S OWN ROUTING QUARANTINE, not the process's.
        #
        # It used to CLEAR a process-wide set, which is wrong in both directions
        # once a process serves more than one run at a time: a concurrent
        # investigation's quarantine narrowed this run's funnel, and starting
        # this one wiped that run's mid-flight. A ContextVar is per-task, which
        # is the boundary a run actually has.
        #
        # Seeded from the process cache rather than empty -- an endpoint this
        # process has already watched reject the harness is worth avoiding on
        # the first call too, and re-learning it costs a step-down.
        try:
            from app.engines.llm_factory import begin_run_quarantine

            begin_run_quarantine()
        except Exception:  # pragma: no cover - routing is never worth a crash
            logger.debug("could not scope the endpoint quarantine", exc_info=True)
        self.dataset_path = dataset_path or self.dataset_path
        # ON THE RECORD, not only in this frame. `_dispatch` never sees
        # the objective, and the flow inspector's reviewer cannot judge
        # whether a reshape serves the question without knowing it.
        self._objective = objective
        # A SPINE, EVEN WHEN THE CALLER DID NOT BRING ONE.
        #
        # `planner.plan` has always existed and does what a plan is for: state
        # the approach before compute is spent, give the loop something to
        # execute against so step 9 still serves the original question, and put
        # hypotheses on the record at step -1, which the comment above calls
        # "the strongest form of pre-registration available".
        #
        # Only `app/api` ever passed one. Every other entry point -- including
        # `scripts/blade/run_task.py`, which is how every benchmark in this
        # effort was measured -- constructed the loop without it, so `self.plan`
        # was None, `_mark_plan_step` returned immediately, and nothing was
        # pre-registered. The engine was built, tested and unreachable from the
        # path it was being judged on.
        #
        # Built HERE rather than in `__init__` because it needs the objective,
        # and a caller who already planned is left alone.
        if self.plan is None:
            self._adopt_plan(self._plan_for(objective))
        # WHAT THE ANSWER HAS TO BE, FILED BEFORE THE EVIDENCE EXISTS.
        #
        # Here, beside the plan, because the contract IS the plan's
        # pre-registration of the ANSWER and filing them apart is how they
        # drift. ONCE PER ASK, not per turn: `parse` makes one schema-
        # constrained call and `run` is entered once, so a run costs one.
        # Re-extracting later -- on a resume, at the finish door, anywhere --
        # would produce a DIFFERENT contract under the same run and void the
        # pre-registration, which is why `ObjectiveContract.from_dict` exists
        # and carries `planner.Plan.from_dict`'s warning word for word.
        #
        # `known_fields` ANNOTATE, they do not constrain: they are what the
        # workspace already holds, so a reader can see the question named
        # something the data does not have. Empty is the ordinary case on a
        # fresh project and costs nothing.
        #
        # NO PROVIDER, NO GUESS. `parse` returns `parsed=False` with one note
        # and every check over it reports UNCHECKED. There is no regex path by
        # design -- a guessed contract would refuse correct answers for reasons
        # nobody could trace. Never worth the run: an extraction that raises
        # leaves the run exactly as it was before this seam existed.
        #
        # AND WHAT THE CONVERSATION ALREADY ASKED, which is the other half of
        # the same sentence and had no caller. `parse` has always taken
        # `context` and always rendered it; this line is the first production
        # call that passes one. Until it did, every ask after the first was
        # extracted as if the project had no past -- the follow-up's own words
        # survived, everything it referred BACK to was dropped, and the empty
        # contract that resulted let the answer gate certify a confidence-1.0
        # answer to a question nobody asked. Nothing is MERGED: the filed
        # contract is whatever this turn's extraction returned, so an operation
        # the user just revoked cannot be inherited. See
        # `objective.continuity_context` for the bound and the measurement that
        # chose text over a merged contract.
        try:
            self._objective_contract = _objective.parse(
                objective, known_fields=self._profiled_columns(),
                context=_objective.continuity_context(
                    self._prior_asks(), current=objective))
        except Exception:  # pragma: no cover - a contract is never worth the run
            logger.debug("could not file the objective contract", exc_info=True)
            self._objective_contract = None
        # Written BEFORE the loop: a workspace has an intent and a direction
        # from the moment it exists, not only if the run reaches the end.
        self._record_workspace_state(objective)
        # AND THE DURABLE RECORD, opened by the RUN rather than by whoever
        # called it. Every entry point except `app/api` left the `runs` row
        # uncreated, so eleven measured field runs persisted nothing at all.
        # `run_graph` never raises. See `engines/run_graph.py`.
        _run_graph.record_request(self.run_id, self.project_id, objective,
                                  plan=self.plan, dataset_path=self.dataset_path or "")
        _triage = _workspace_triage_note(self.project_id, objective)
        self._workspace_context = _triage
        if _triage:
            history.append(_triage)

        # THE CEILING IS RECONSIDERED EACH STEP, so the loop is bounded by the
        # hard limit and broken by the current one. `self.max_steps` stays the
        # ceiling every existing reader reports; it is now allowed to move.
        self._budget_notes = []
        # WHAT THE MODEL DECLARED AT THE FINISH DOOR, reset for the reason
        # `_budget_notes` is: a second `run` on one loop must not inherit the
        # first run's account of what answered what.
        self._cites = []
        self._unanswered_slots = []
        # THIS RUN'S FLOW RECORD, and a RESET for the same reason `budget_notes`
        # is one: a second `run` on one loop must not inherit the first's
        # account of what happened to its data. It is POINTED AT per tool call,
        # in `_execute`, not here -- a scope opened here would still be open
        # after this run returned.
        self._flow = _fi.FlowLedger()
        # THE USER'S OWN FILES, recorded before the run can add to them. A
        # replay seeds from exactly these, so "what did the data say" and "what
        # did this run make up" stay separable for the rest of the run.
        try:
            from app.engines import workspace_tools as _wt

            self._replayer.remember_originals(
                _wt.resolve_in_project(self.project_id, "."))
        except Exception:  # pragma: no cover - no workspace yet
            logger.debug("could not record original files", exc_info=True)
        _progress_window: list[Any] = [_budget.snapshot(self)]
        # The baseline an EXTENSION is judged against: what the run knew when
        # its ceiling last moved. Without it, one finding early on justifies
        # every later extension — measured, a run given 2 steps grew its
        # ceiling on the strength of a single profile.
        _since_change = _progress_window[0]
        #: The step a deadlock was last pointed out at. Kept here rather than in
        #: the budget engine for the same reason as the baseline above: that
        #: engine holds no state, so it cannot fall out of step with the run.
        _last_nudge = 0
        for i in range(_budget.HARD_CEILING):
            if i >= self.max_steps:
                # THE MOVABLE CEILING, and it is a `break`, which is exactly
                # the trap this line walked into once: `for/else` runs only on
                # exhaustion, so the settlement that used to live at the bottom
                # of the loop stopped running the moment this exit appeared,
                # and every ceiling-stopped run with real measurements went
                # back to reporting a bare failure. Settled here, explicitly.
                self._settle_at_ceiling(result, self.max_steps)
                break
            # HEADROOM. Checked BEFORE the call, for the same reason budget.py
            # refuses before the call: afterwards the tokens are gone. A run
            # must never spend its last token on a step and be left with
            # nothing to write the answer with.
            remaining, reserve = self._headroom()
            if remaining is not None:
                if remaining < reserve:
                    # Not even one more call fits. Stop, and spend what is left
                    # writing up what was measured rather than on a step whose
                    # result nobody would ever read.
                    detail = (
                        f"the token budget ran out at step {i}: ~{remaining} tokens left, "
                        f"below the ~{reserve} a finish turn was measured to need"
                    )
                    if not self._finish_partial(result, detail, "budget_exhausted"):
                        # Nothing was measured, so there is nothing to write up
                        # and no partial result to claim. Absence is a real
                        # value: this run really did fail.
                        result.stopped_reason = "budget_exhausted"
                        result.stopped_detail = detail
                    break
                if (remaining < reserve + self._measured_step_cost(i, reserve)
                        and not self._told_last_step):
                    # Room for ONE more STEP. Say so, while there is still a
                    # call left to say it in — a notice the budget then refuses
                    # to deliver is the same as no notice at all.
                    #
                    # THE WINDOW IS ONE STEP WIDE, NOT ONE CALL. It was
                    # `2 * reserve` — one call of reserve plus one call of room
                    # — and a STEP is 3.2 CALLS by this file's own
                    # `MEASURED_CALLS_PER_STEP`: a structured-output repair, a
                    # strategy step-down, a gate refusal and an adjudication
                    # bounce each spend a CALL inside the same step. So the
                    # check at the top of a step could see room, the step could
                    # spend four calls, and `remaining` arrived at the next
                    # check below zero having jumped the window whole.
                    #
                    # MEASURED, FIELD_10, gpt-oss-20b on both domains: the run
                    # stopped at step 11 of 18 with `remaining` at **-22,345**
                    # and **-21,927** against reserves of 16,895 and 16,428 —
                    # so one step moved `remaining` by at least 39,240 across a
                    # window 16,895 wide. Both runs had called `finish` three
                    # times, had the measurements, and never wrote an answer.
                    #
                    # AND THE WIDENING IS THIS RUN'S OWN ARITHMETIC, not a
                    # constant: `_measured_step_cost` divides what this run has
                    # actually spent by the steps it actually took. A multiplier
                    # chosen here would be a number fitted to the task we
                    # happened to measure, and on a run whose steps are cheap it
                    # would announce a last step that was four steps away —
                    # which is the false statement `_deadlock_note` refuses to
                    # make ("OUT OF ROAD on a run that still has twenty steps").
                    # Floored at `reserve`, so this can never fire LATER than
                    # the old `2 * reserve` did.
                    #
                    # The old note: this window is `reserve` wide, so it only
                    # works while `reserve` is at least what one turn costs. It
                    # was not: the
                    # reserve counted the PREVIOUS prompt with no allowance for
                    # the observation about to be added to it, and on turn 1 it
                    # counted no prompt at all — so `remaining` stepped straight
                    # over the window, the model was never told, and its queued
                    # finish() was thrown away for the harness write-up
                    # (reproduced at max_total_tokens=9,136 and 10,915: told-
                    # last-step False on every call). `_headroom` is where that
                    # is fixed; `test_the_last_step_notice_cannot_be_stepped_
                    # over` sweeps a range of ceilings rather than trusting one.
                    #
                    # Into the OBSERVATION stream, because that is what the
                    # model reads and acts on. An agent told "this is your last
                    # step, conclude" behaves completely differently from one
                    # cut off mid-thought: it writes the answer it has instead
                    # of opening a line of enquiry it will never close.
                    self._told_last_step = True
                    history.append(self._last_step_notice(remaining, reserve))

            # AND THE OTHER CEILING, WHICH HAD NO NOTICE AT ALL.
            #
            # This harness has owned a measured "this is your last step" notice
            # for as long as it has had a token budget, and the sentence above
            # states what it is worth: "an agent told 'this is your last step,
            # conclude' behaves completely differently from one cut off
            # mid-thought". It was wired to ONE of the two ceilings that can end
            # a run. The step ceiling — the `break` at the top of this loop —
            # fired with no warning of any kind, and
            # `grep "steps remaining|steps left|max_steps"` over
            # `prompt_compiler.py` returns nothing: the model was never told its
            # step budget in any form, on any turn.
            #
            # WHY THAT PENALISES CAPABILITY, which is the user's complaint
            # stated mechanically. The step ceiling is the ceiling a PERSISTENT
            # run meets. A model that concludes early never reaches it and never
            # needed the notice; a model that keeps investigating is the only
            # one that does, and it was the only one that got nothing. MEASURED,
            # FIELD_10 limit task, 18 steps, three models, two domains each:
            # gpt-oss-120b reached the step ceiling on both domains, called
            # `finish` ZERO times, and handed the user the harness's partial
            # write-up. qwen3-8b concluded at step 6 and wrote the best answer
            # of the six.
            #
            # ONE FLAG FOR BOTH DOORS. Whichever budget arrives first owns the
            # notice; being told twice in one run is noise, and the advice is
            # identical because it does not depend on which ceiling ran out —
            # see `_LAST_STEP_INSTRUCTION`.
            #
            # READ AT THE TOP OF THE STEP, so a ceiling that has already moved
            # is reflected: `_budget.reconsider` may widen `self.max_steps` at
            # the END of a step, and the widening branch below clears this flag
            # for exactly that reason. A run told it is on its last step and
            # then handed four more has been lied to in the one message meant to
            # make it conclude.
            if not self._told_last_step and i + 1 >= self.max_steps:
                self._told_last_step = True
                history.append(self._final_step_notice(i + 1, self.max_steps))

            action = self._next_action(objective, dataset_path, history)
            # Refreshed on EVERY turn, including the ones that end the run. A
            # panel written only on the way out would describe the last prompt
            # of a finished run and nothing during it, which is the half a user
            # watching a run actually wants.
            if self.context_usage is not None:
                result.context_usage = self.context_usage.to_dict()
            if action is None:
                # Name the ACTUAL cause. "no_model" used to cover a budget
                # refusal, an open circuit breaker and a schema failure as well
                # as a genuinely absent provider — four facts needing four
                # different user actions, reported as one.
                reason = classify_stop(
                    self._last_reason, first_step=(i == 0),
                    # The layer's own classification, when it made one. Falls
                    # back to reading `self._last_reason` when it did not.
                    kind=getattr(self, "_last_kind", ""))
                detail = self._last_reason or "the LLM layer gave no reason"
                # A budget refusal on a run that MEASURED something is not a
                # failure, and must not delete what it measured. The headroom
                # check above normally prevents ever arriving here; this is the
                # backstop for the cases it cannot see (a repair loop inside one
                # call, a step whose observation was far larger than the last).
                # ANY exit, not just an exhausted budget. `_finish_partial`
                # returns False when nothing was measured, so it is its own
                # guard -- and the `budget_exhausted` test that used to stand
                # here threw away three good steps of task 01A when one
                # malformed response arrived as `schema_failure`.
                #
                # The stop reason still says WHICH door it was: a schema failure
                # and a spent budget need different things from the user. What
                # changes is only that the work survives.
                #
                # `_finish_partial` is handed the door and reports
                # `<door>_partial`; it used to report `budget_partial` whatever
                # came through, so the re-run's schema failure arrived at the
                # user as a budget problem and sent them to raise a ceiling that
                # had nothing to do with it.
                if not self._finish_partial(result, detail, reason):
                    result.stopped_reason = reason
                result.stopped_detail = detail
                break

            action = _normalise_action_args(action, project_id=self.project_id)
            tool = str(action.get("tool") or "").strip()
            inferred_tool = ""
            # WHICH DECLARATION WAS REPLACED, "" when there was none. One notice
            # has two producers and told only the first one's story — see the
            # NOTE this feeds.
            replaced_tool = ""
            if not tool:
                tool = inferred_tool = _tool_from_args(action, self.dataset_path)
            else:
                # A tool that cannot run as called, when the payload names one
                # that can. The declared name arrives from the harmony envelope
                # as readily as from the JSON, and the two disagree.
                routed = _tool_that_can_run(action, tool, self.dataset_path)
                if routed != tool:
                    replaced_tool = tool
                    tool = inferred_tool = routed
            thought = str(action.get("thought") or "")

            # `summarise` is what `finish` does. The planner can plan it, so the
            # loop must be able to execute it — a plannable action with no
            # handler was silently SKIPPED, and the plan quietly lost a step.
            # THE STRICTER DOOR IS THE SAME DOOR, and so is the plan's name for
            # it. Both aliases are rewritten to `finish` before anything else
            # looks at the action, so every gate below -- the grounding gate,
            # the ten adjudications, the rate clash, the anti-hallucination
            # gate -- runs on exactly the code path it ran on yesterday. A
            # second finish branch would be a second place for those refusals
            # to drift out of agreement, and this file has paid for that shape
            # before.
            #
            # THE DECLARATION IS STASHED, NOT VALIDATED HERE. A refused finish
            # bounces and the model gets another turn, so the binding that
            # counts is the one attached to the answer that SURVIVES;
            # validating on every attempt would file the bindings of answers
            # that were never given. Re-assigned rather than extended for the
            # same reason: a `summarise` after a refused `finish_with_claims`
            # declared nothing, and it must not inherit the refused turn's
            # cites.
            if tool in _FINISH_ALIASES:
                tool = "finish"
                self._cites = [c for c in (action.get("cites") or [])
                               if isinstance(c, Mapping)]
                self._unanswered_slots = [
                    str(s).strip() for s in (action.get("unanswered_slots") or [])
                    if str(s).strip()
                ]

            # AFTER the `summarise` rewrite, so a plan step the run satisfied
            # by summarising is not counted as a departure from itself.
            self._note_route_departure(tool)

            # THE GROUNDING GATE, enforced. Placed here and not inside either
            # branch because both halves pass through this line: the finish door
            # and the read_file monoculture are one rule, and splitting it would
            # put two copies of "has this run observed anything" in the loop.
            # AFTER the summarise rewrite, so `summarise` cannot walk out the
            # exit `finish` was just refused. See `_ground_refusal`.
            _ground_note = self._ground_refusal(tool)
            if _ground_note:
                # A REFUSAL COSTS A STEP AND A CALL, and this comment said it
                # cost no step. `_refused_turn` — the function this branch calls
                # — says the opposite in its own docstring, in capitals: "every
                # turn consumes `i`". The docstring is right; `continue` returns
                # to a `for i in range(...)` and the `i >= self.max_steps` test
                # at the top does not care why the turn ended. Three statements
                # in this file believed the comment, two of them addressed to
                # the model, and `test_a_refused_turn_costs_a_step_and_says_so`
                # now pins all four to the loop's own arithmetic.
                #
                # MEASURED, FIELD_10: of gpt-oss-120b's 36 steps across the two
                # domains, 19 (52.8%) were calls refused before execution, each
                # one announced to it as free; qwen3-8b spent 1 of 11 (9.1%) and
                # gpt-oss-20b 7 of 22 (31.8%). The share of a run's budget this
                # harness confiscates while calling it free rises with the
                # model's persistence, which is the user's complaint — "bigger
                # models get worse" — as arithmetic.
                #
                # A refusal still costs a CALL too: ~8.4k of
                # preamble and history every time. Bouncing until `max_steps`
                # would relocate the waste rather than remove it, which is the
                # whole complaint against the thing this replaces. So the gate
                # gets `MAX_GROUND_REFUSALS` tries to move the model onto a
                # grounding tool and then stops the run on the reason that was
                # already true at step `_GROUND_BY`: it has nothing, and nothing
                # it is doing will get it anything.
                #
                # CONSECUTIVE, and reset below. A run that bounces once, grounds
                # nothing, does real work and bounces again later has not spent
                # its allowance — only a run that is stuck against the gate has.
                #
                # AND ONLY PAST `_GROUND_BY`. Counting Hook B's refusals here
                # killed the run at step 2 — one turn before the door it was
                # holding shut would have opened again — so a model that only
                # ever emits `finish` was stopped rather than released, and the
                # brief's "it self-releases at step 3" was false in the code
                # that claimed it. Hook B closes a door for three steps; only
                # Hook A, which fires after the model has been told plainly to
                # go and measure something, may end the run.
                #
                # AND ONLY FOR A RUN THAT NEVER REACHED FOR ONE. This is the
                # distinction the gate was missing, and DABstep 1273 is what it
                # cost. `has_grounding` counts grounding SUCCESSES, so it cannot
                # tell apart:
                #   (a) a run that called nothing from `_LOCAL_GROUNDING` at all
                #       — the read_file monoculture, 8 measured runs, stuck; and
                #   (b) a run that called one and got InvalidArguments back —
                #       which is TRYING, and is already owned by the repair and
                #       `recovery` paths.
                # 1273 is (b): it opened `list_files`, `read_file`, then
                # `test_precedence` without `feature`/`target`. The gate narrowed
                # at step 3, the malformed call left `has_grounding` false, the
                # refusals ran out and the run was killed at 3 steps with no
                # answer — on a task that reaches its published 0.120132 in 6.
                # Narrowing a run to the grounding tools and then killing it for
                # a malformed call to one of them removes every exit and then
                # punishes the model for the only move left open.
                #
                # WHY THE 62-RUN SIMULATION COULD NOT SHOW THIS: "0 of 28
                # finished runs harmed" was measured on 28 RECORDED OPENINGS,
                # where every finished run happened to ground by step 2. It says
                # nothing about the opening DISTRIBUTION, and 1273 has since
                # produced both openings on different days. A slow-start run
                # that would have profiled at step 4 is invisible in that data.
                #
                # The NARROWING still applies to (b) — `read_file` stays gone,
                # which is the token defect — so the only thing an attempt buys
                # is the turns to get the arguments right. The bound is then
                # `max_steps`, as it was before this gate existed, and a refused
                # turn carries no 28.6 KB observation into the history that the
                # next turn re-sends.
                self._ground_refusals += 1
                if (self._ground_refusals > MAX_GROUND_REFUSALS
                        # STEPS TAKEN, NOT HISTORY ENTRIES — `i` is the loop's
                        # own counter and `_GROUND_BY` is a number of steps.
                        # See the note at the narrowing site in `_next_action`:
                        # the triage note and every gate refusal add history
                        # entries that are not steps, so this condition used to
                        # move with the contents of the user's workspace.
                        and i >= _GROUND_BY
                        and not any(s.tool in _LOCAL_GROUNDING
                                    for s in result.steps)):
                    self._refused_turn(result, history, i, tool, thought, action,
                                       _ground_note, sorted(self._ground_gate or ()))
                    result.stopped_reason = "ungrounded"
                    result.stopped_detail = _UNGROUNDED_DETAIL
                    break
                # THE SET THE NOTE WAS BUILT FROM, not a second one.
                # `_ground_refusal` prints `self._ground_gate` as prose ("only
                # these can run"); this files the same allow-list structured,
                # so a reader of the artifact can ask what was open at the
                # refusal without parsing the sentence. See `Step.options`.
                self._refused_turn(result, history, i, tool, thought, action,
                                   _ground_note, sorted(self._ground_gate or ()))
                continue
            self._ground_refusals = 0

            if tool == "finish":
                raw_answer = str(action.get("answer") or "")
                # WHAT THE HARNESS WROTE THIS RUN, read off the record rather
                # than kept in a second place. `_refused_turn` files every
                # refusal it composes as a `Step` whose `error_class` is in
                # `recovery.NOT_RUN` -- the one existing name for "this call
                # never ran" -- and its `observation` IS the text the model was
                # shown. So the strip is keyed on provenance: no new field, no
                # list of markers to keep up to date, and a refusal added to
                # the door next round is covered the day it is written.
                answer = _without_harness_feedback(
                    _without_figure_placement(raw_answer),
                    said=[s.observation for s in result.steps
                          if s.error_class in _recovery.NOT_RUN and s.observation],
                )
                # A pre-registered hypothesis that was REFUTED, or answered by a
                # test that cannot evaluate it, may not be reported as a result.
                # Bounced ONCE — the model gets the verdict and a turn to revise;
                # a second finish is accepted and carries the verdict with it, so
                # this can never trap a run in a loop.
                # THE GATES ARE ASKED TOGETHER, and ONE refusal carries all of
                # them.
                #
                # Each was written as its own one-shot bounce sharing
                # `_finish_bounced`, so a run could be sent back at most once in
                # total -- correct, because a run near its step ceiling cannot
                # afford two. But the single bounce went to whichever gate was
                # checked FIRST, and a run with two problems heard about one.
                # It then fixed exactly that one and shipped the other, which is
                # a model behaving correctly on incomplete instructions.
                #
                # MEASURED, DABstep 1273 on gpt-oss-120b: the formula gate
                # fired, the model read the manual and recomputed exactly as
                # asked, and still answered 0.117667 against a true 0.120132 --
                # because the second defect, a filter that dropped every
                # unscoped rule, was never mentioned to it.
                #
                # The bounce BUDGET is unchanged and no new refusal is
                # introduced: nothing is blocked that would have passed before.
                # What changed is that the one bounce is no longer spent on an
                # arbitrary one of the reasons.
                blocking = self.blocking_adjudications()
                # THE TWO GATES THAT JUDGE A NON-ANSWER, kept apart from the
                # rest only so they can be allowed their own single bounce when
                # another gate has already spent the run's. Both are still asked
                # here, still carried in one refusal, still bounded.
                abstention = [r for r in (
                    self._finish_with_no_answer(action, answer),
                    self._abstained_on_a_measurement(result.steps, answer),
                    self._abstained_against_the_profile(answer),
                ) if r]
                refusals = abstention + [r for r in (
                    _result_block_in_final_answer(raw_answer),
                    self._adjudication_refusal(blocking) if blocking else "",
                    self._unadjudicated_reproduction(answer),
                    self._answer_not_self_contained(objective, answer),
                    self._missing_lead_margin(objective, answer),
                    # THE PLAN'S OWN UNFINISHED BUSINESS. Measured: 35 of 70
                    # completed runs carried unexplained obligations, and the
                    # tracker that knows has been read by three other surfaces
                    # and never by this door.
                    self._missing_requested_deliverable(objective, result.steps),
                    self._unmet_obligations(),
                    self._invented_formula(result.steps, answer),
                    self._nothing_matched_a_rules_table(result.steps, answer),
                    self._selected_from_a_rules_table(result.steps, answer),
                    self._answer_contradicts_objective_ranking(answer),
                    self._invented_model_family(result.steps, answer),
                    self._answer_quotes_a_superseded_figure(result.steps, answer),
                    self._mislabelled_option(answer),
                    self._reported_as_confirmed(answer),
                ) if r]
                allowed = not self._finish_bounced or (
                    bool(abstention) and not self._abstention_bounced)
                if refusals and allowed:
                    self._finish_bounced = True
                    if abstention:
                        self._abstention_bounced = True
                    observation = ("\n\n".join(refusals)
                                   + self._unresolved_notes(result.steps))
                    self._refused_turn(result, history, i, "finish", thought,
                                       action, observation)
                    continue

                # THE QUESTION HAS NO ANSWER — checked before the gate.
                #
                # A run declaring this is not making claims the gate could
                # refuse; it is reporting what is missing. Sending it through
                # the evidence gate anyway would file "there is no answer" as
                # "the answer was unsupportable", which are different findings
                # and lead a reader to different actions.
                #
                # The answer is still REQUIRED and still recorded: "cannot be
                # answered" without saying what is missing is not a finding,
                # it is a shrug.
                if bool(action.get("unanswerable")):
                    result.answer = answer
                    result.gate = AntiHallucinationEngine.check(
                        answer, self.ledger).to_dict()
                    self._mark_plan_step("summarise", i)
                    # "The data cannot answer this" is a claim ABOUT THE DATA,
                    # and a run that measured none of it has not established
                    # it. Without this line the branch is a door out of the
                    # ledger check below: MEASURED, DABstep dev 70 answered
                    # "yes … elevated monthly fraud levels" from an empty
                    # ledger, and the same sentence re-filed with
                    # `unanswerable=true` would be preserved verbatim under a
                    # stop reason that calls it a finding. An honest
                    # unanswerable run is not harmed — establishing that no
                    # column records X is what `profile_dataset` and
                    # `inspect_rows` do, and either one grounds.
                    #
                    # AND THAT LAST SENTENCE IS TRUE OF A MISSING COLUMN AND
                    # FALSE OF A MISSING FILE, which is the half of it that
                    # cost 9 runs. `profile_dataset` on a path that is not
                    # there returns `capability_unavailable` and grounds
                    # nothing, so a run that is RIGHT about an absent input
                    # had no reachable way to be filed as anything but a
                    # failure. `_absent_named_inputs` asks the FILESYSTEM
                    # about the paths the USER'S objective named -- never the
                    # answer's prose -- and a run that says a present file is
                    # missing still lands on the floor below.
                    result.stopped_reason, _detail = (
                        self._settle_without_grounding(answer, "unanswerable"))
                    if _detail:
                        result.stopped_detail = _detail
                    break

                # AN AMBIGUITY THE HARNESS FOUND MAY NOT BE RESOLVED IN SILENCE.
                #
                # MEASURED, DABstep task 49: the run held 2,955 fraud in 29,760
                # NL transactions and 2,493 in 22,976 BE ones, ranked by the
                # total, and finished on NL. The expected answer is BE, which
                # leads per transaction. It did this in SIX steps — faster than
                # the fifteen it once took to get it right, which is the wrong
                # thing to get better at. A run that ends sooner on a worse
                # answer has not improved; steps are cheap and being confidently
                # wrong is not.
                #
                # So a detected total-vs-rate clash is a finish condition, not a
                # footnote. The model may still choose the total — that is often
                # the right answer — but it has to have SEEN the other one.
                unresolved = self._unresolved_rate_choice(answer)
                if unresolved and self._rate_refusals < MAX_GATE_REFUSALS:
                    self._rate_refusals += 1
                    observation = self._rate_choice_refusal(unresolved)
                    self._refused_turn(result, history, i, "finish", thought,
                                       action, observation)
                    continue

                # THE SAME CONDITION FOR A CONTESTED FILTER READING. The
                # sensitivity probe already re-ran the run's own op list with
                # the excluded rows kept and reported BOTH numbers. Measured on
                # DABstep 1273, the run answered from the contested reading
                # anyway — five steps after being handed the other one, in an
                # observation it could scroll past. An observation is not a
                # gate, and this is the same finish condition a total-vs-rate
                # clash already earns.
                open_readings = self._unresolved_reading_choice(answer)
                if open_readings and self._reading_refusals < MAX_GATE_REFUSALS:
                    self._reading_refusals += 1
                    observation = self._reading_choice_refusal(open_readings)
                    self._refused_turn(result, history, i, "finish", thought,
                                       action, observation)
                    continue

                # THE FINISH GATE. The model's own words are checked against
                # what was observed BEFORE the loop is allowed to end, because
                # "looks done" is the only other signal available and it is the
                # one that makes the user the verification loop. This check
                # already existed and ran one line too late: the answer was
                # accepted, stamped "finished", and the verdicts travelled
                # beside it for a human to read. Nothing acted on them.
                self._emit_phase("gate")
                gate = AntiHallucinationEngine.check(answer, self.ledger)
                unsupported = self._unsupported_claims(gate)
                central_unverified = self._central_unverified_claims(gate, answer)
                if central_unverified:
                    if self._gate_refusals < MAX_GATE_REFUSALS:
                        self._gate_refusals += 1
                        self._refused_finish = (answer, gate)
                        observation = self._central_unverified_refusal(
                            central_unverified, answer)
                        self._refused_turn(result, history, i, "finish", thought,
                                           action, observation)
                        continue
                    result.answer = answer
                    result.gate = gate.to_dict()
                    result.stopped_reason = "uncertified"
                    result.stopped_detail = (
                        "central claims in the final answer were not verified by any "
                        "recorded step"
                    )
                    break
                if unsupported:
                    if self._gate_refusals < MAX_GATE_REFUSALS:
                        self._gate_refusals += 1
                        self._refused_finish = (answer, gate)
                        observation = self._gate_refusal(unsupported, answer)
                        self._refused_turn(result, history, i, "finish", thought,
                                           action, observation)
                        continue
                    # The bound. Same shape as max_steps: the work stands, the
                    # conclusion does not, and it is reported as UNCERTIFIED
                    # rather than complete. `finished` is the only reason that
                    # means the question was answered, so this cannot be
                    # mistaken for one by any reader of `run_status`.
                    result.answer = answer
                    result.gate = gate.to_dict()
                    result.stopped_reason = "uncertified"
                    result.stopped_detail = self._unsupported_detail(unsupported)
                    break

                # NOTHING WAS MEASURED, SO NOTHING CAN BE ASSERTED.
                #
                # The gate above reads the ANSWER; this reads the RUN. A bare
                # proper noun or a short qualitative sentence yields no
                # extractable claim, so `claims_checked` is 0, the gate calls
                # the answer `vacuous`, and vacuous deliberately does not
                # refuse — see `_unsupported_claims`, where that decision is
                # correct and load-bearing: "I could not determine X" is
                # vacuous too, and refusing it would finish only confident
                # answers. The hole it leaves is the UNMEASURED assertion,
                # which is textually indistinguishable from the modest one and
                # structurally its opposite.
                #
                # Whether the run grounded anything needs no parsing. MEASURED,
                # DABstep unseen 61: 3 steps, `run_python` only, ledger empty,
                # answered "Martinis_Fine_Steakhouse" — filed `finished` /
                # `complete`. MEASURED, DABstep dev 70: `read_file` +
                # `run_python`, ledger empty, answered "yes … elevated monthly
                # fraud levels" where the true answer was "Not Applicable" —
                # a correct abstention turned into a confident error. Both ran
                # only tools whose output is the model's own word (see
                # `_MODEL_AUTHORING_TOOLS`), so neither had anything to stand
                # on. `_partial_answer` already refuses the same shape on the
                # partial door — "a run that grounded nothing has measured
                # nothing" — and this is that rule on the door that ends with
                # an answer.
                #
                # `has_grounding` is the registry's own definition, not a
                # second list: a RESULT_BLOCK the harness re-derived grounds,
                # so even the `run_python`-only run above had a reachable way
                # to satisfy this, and `open_page` / `read_document` /
                # `fetch_source` ground as EXTERNAL_SOURCE, so a run working
                # from fetched material is not caught by it either. What stays
                # ungrounded is the run that only ever read its own output
                # back — which is the defect, stated exactly.
                #
                # IT SETTLES, IT DOES NOT REFUSE, and that is the whole design.
                #
                # The edit this would ask for — go and measure — is real, but
                # it is not an edit to the ANSWER, which is all a finish
                # refusal can ask for: the run is ungrounded whatever words it
                # picks, so every revision returns the same verdict and the
                # attempts go on rewording. That advice is worth giving BEFORE
                # the run is spent, and that is where it now lives, in
                # SYSTEM_RULES. Worse, a refusal makes two live harness texts
                # false — SYSTEM_RULES and `_gate_refusal`'s third exit both
                # promise that "I could not determine X" is not refused, and it
                # is the sentence a model writes precisely when it has nothing
                # — so the harness would refuse the answer it had just
                # instructed the model to give. Both texts stay literally true
                # below: this gate refuses nothing at all. It decides what the
                # run is FILED AS, which is a fact the harness owns and the
                # model does not.
                #
                # THE HONEST NON-ANSWER SURVIVES INTACT: it is returned to the
                # user verbatim as `result.answer`, with its gate row. What it
                # does not get is `finished` / `complete`, because a run that
                # measured nothing did not answer the objective — it reported
                # that it could not, which is a true thing to say and not a
                # success to file.
                result.answer = answer
                # ONE SETTLEMENT FOR BOTH ABSENCE SHAPES. Two fixes landed
                # on this line independently -- `_grounded_absence_answer`
                # (grounded, and the model forgot to flag its negative result)
                # and `_settle_without_grounding` (nothing grounded, and a path
                # the objective named is not in the workspace). They are not
                # duplicates: they cover disjoint halves of `has_grounding`, and
                # the measured 11-of-20 case is the second one. Keeping both
                # calls here would have been one fact decided in two places, so
                # the helper owns the whole decision and is handed the gate.
                result.stopped_reason, _detail = self._settle_without_grounding(
                    answer, "finished", gate=gate)
                if _detail:
                    result.stopped_detail = _detail
                self._mark_plan_step("summarise", i)
                result.gate = gate.to_dict()
                # No `if not gate.safe` branch here any more: `safe` is exactly
                # "no blocking verdict", the gate above refuses on precisely
                # those, and `annotated()` returns the text unchanged anyway.
                # A finished run is one that got past the gate.
                # THE MEASURE THIS ANSWER RANKED BY, disclosed whichever way it
                # went. Harness-written, appended after the model's words, not
                # removable by anything the model can say.
                #
                # This is where the total-vs-rate clash ENDS, and it deliberately
                # does not end with the harness picking. MEASURED, DABstep task
                # 49: the aggregation reported that NL leads on total fraud and
                # BE leads per transaction, the model was shown that, printed
                # both sets of numbers, and answered NL. That is a defensible
                # reading — "the most fraud" is a real question with a total
                # answer — and the benchmark happens to want the other one.
                #
                # Tightening a prose check until the model flips would be
                # writing an answer key into the product. What the harness owes
                # the reader is the fact that the answer is measure-dependent
                # and what the other measure gives. A reader can then disagree
                # with it, which is the point.
                # THE REPRODUCTION VERDICT GOES ON THE ANSWER, because it is
                # the answer: a run whose objective was "reproduce this paper"
                # has not reported anything until it says which claims did.
                # Appended by the HARNESS from the protocol, so the summary a
                # reader sees cannot disagree with the adjudication.
                _protocol = _reproduce.load(self.project_id)
                if _protocol.claims:
                    _sections = [
                        _reproduce.report(_protocol),
                        _reproduce.checks_report(
                            _reproduce.consistency_checks(_protocol)),
                    ]
                    result.answer = (answer or "") + "\n\n---\n" + "\n\n".join(
                        x for x in _sections if x)
                    answer = result.answer

                standing = [
                    c for c in self._rate_clashes
                    if str(c.get("topByTotal", "")).lower() in (answer or "").lower()
                ]
                if standing:
                    result.answer = (answer or "") + "\n\n---\n" + "\n".join(
                        ["THIS ANSWER DEPENDS ON WHICH MEASURE WAS RANKED:"]
                        + [f"  {c.get('note')}" for c in standing]
                    )
                    answer = result.answer

                # PRECISION THE ANSWER DROPPED is NOT appended here, and that is
                # a decision rather than an omission. A figure that states fewer
                # digits than the record now says so in its own gate verdict
                # (`_judge_numeric`), which travels beside the answer; when the
                # figure is not merely rounded but mis-transcribed it blocks,
                # and `_gate_refusal` puts the recorded value in front of the
                # run with a turn left to fix it. Appending a harness footnote
                # on top of that would mutate `result.answer` — the field this
                # loop hands back verbatim — on runs that rounded correctly and
                # did nothing wrong, to repeat a fact already carried twice.
                if blocking:
                    # Written by the harness, appended after the model's words,
                    # and not removable by anything the model can say.
                    #
                    # AND WRITTEN FOR THE READER, WHICH IS THE WHOLE OF THIS
                    # EDIT. This line used to append
                    # `self._adjudication_refusal(blocking)` -- the BOUNCE, the
                    # text composed to send the model back for another turn,
                    # in the second person, naming internal machinery and
                    # arguing about which exits are open to it.
                    #
                    # MEASURED on the live store: 6 of 133 non-empty output-node
                    # answers carry "ADJUDICATION (the harness, not you)", and a
                    # fresh pair of runs reproduced it today on two unrelated
                    # domains -- a 220-character answer followed by ~1,015
                    # characters of instructions addressed to the model, filed
                    # `complete`. The strip at the top of this branch cannot
                    # reach it: it runs on what the MODEL wrote, 300 lines
                    # earlier, and this append happens after it.
                    #
                    # The verdict still travels and the reader still cannot
                    # miss it. What is dropped is the half that was never
                    # theirs to read.
                    result.answer = (
                        (result.answer or "")
                        + "\n\n---\n"
                        + _adjudication_for_the_reader(blocking)
                    )
                break

            started = time.perf_counter()
            # HAS THIS ALREADY BEEN PROVEN NOT TO WORK?
            #
            # MEASURED across 131 runs: 44% contain a failed step and 14%
            # repeat the SAME error class — 09B spent 17 of its 39 steps on one
            # of them. `capabilities.ErrorClass` has always said which failures
            # admit an unchanged retry ("retry semantics, not prose"), and
            # nothing read it. `recovery.assess` does, off the run's own steps.
            #
            # Before `_execute`, because the value is in not spending the step.
            # Bound BEFORE the branch, because `step.provenance` is read on
            # every path and a name bound only inside the executing branch
            # carries silently from the previous iteration on a refused step.
            _prov: Optional[_Check] = None
            # Initialised on EVERY path: recovery refusals skip `_execute`, but
            # the Step construction below still reads the grounding label.
            _declared_kind = None
            recovery_steps = result.steps
            if tool == "test_hypothesis":
                reset_after = self._last_matching_registration_step(result.steps, action)
                if reset_after is not None:
                    recovery_steps = [
                        s for s in result.steps
                        if int(getattr(s, "index", -1) or -1) > reset_after
                    ]
            recovery = _recovery.assess(
                tool, action, _recovery.attempts_from_steps(recovery_steps),
                steps=result.steps,
                root=str(wt.resolve_in_project(self.project_id, ".")),
            )
            # THE STRUCTURED SET, kept for the step this refusal becomes. The
            # note is prose and gets truncated; this does not. See `Step.options`.
            _recovery_options = tuple(recovery.options or ())
            if recovery.refuses:
                observation, ok, error_class = recovery.note, False, "RefusedAsFutile"
            else:
                # WHOSE OUTPUT IS ANY NEW FILE? Decided by lineage, not by
                # tool: files appearing while a model-authoring tool runs are
                # the model's, and so are files a harness tool derives FROM one
                # of those — a transform of a fabrication is a fabrication. A
                # harness transform of an ORIGINAL dataset stays clean, which is
                # the path the refusal below sends runs down.
                _tainted_source = any(self._authored_by_the_model(_s)
                                     for _s in self._source_of(action))
                # `_SNAPSHOT_TRIGGER`, NOT `_MODEL_AUTHORING_TOOLS`: `delegate`
                # authors nothing itself and a subagent under it authors
                # everything, so keying the watch on the parent step's tool name
                # let a subagent's CSV walk past every provenance check in the
                # product. `_watch` is separate from `_before is not None`
                # because a snapshot that FAILED is also None, and "was not
                # watched" and "could not be checked" are different facts.
                _watch = tool in _SNAPSHOT_TRIGGER or _tainted_source
                _before = self._workspace_snapshot() if _watch else None
                # WHAT THIS STEP WROTE, as the tool reports it. Reset here and
                # read into the Step below, so a tool that chooses its own
                # output name can still say what that name was. See
                # `Step.produced`.
                self.state.begin_step()
                observation, ok, error_class = self._execute(tool, action, i)
                # THE REPLY `_ONE_LINE_NOTE` PROMISED. A compressed tool was
                # shown to the model as a headline with no arguments, under a
                # note saying the harness would supply them on demand. When
                # such a call fails, supply them -- all of them, once -- rather
                # than one guard's worth per step. See `specification_of`.
                # `None` until a prompt has been built: unknown reachability
                # adds nothing rather than adding it to everything.
                _reach = self._reachable_this_turn
                if not ok and _reach is not None and tool not in _reach:
                    spec = specification_of(tool)
                    if spec and spec not in str(observation or ""):
                        observation = (
                            # NOT "you have not seen its arguments" -- that was
                            # false, and it shipped. `_clip` keeps the first
                            # sentence of a catalogue block and every block
                            # OPENS with its signature, so `read_page(url)` and
                            # `edit_file(path, old_string, new_string)` were on
                            # screen when the model called them. What a one-line
                            # entry drops is the case law, not the arguments.
                            #
                            # `specification_of`'s docstring was corrected when
                            # that was measured; this string was not, so the
                            # prose and the code disagreed about the same fact.
                            f"{observation}\n\n{tool} was on one line this turn, so you "
                            f"have its signature but not its conditions. Here is the "
                            f"full specification:\n{spec}"
                        )
                if _watch:
                    # UNKNOWN IS RECORDED, not swallowed. `_prov.ran` False means
                    # the snapshot could not be taken and anything this step
                    # wrote is unattributed -- which used to be reported, all the
                    # way downstream, as "this step wrote nothing".
                    _written, _prov = self._note_model_writes(_before)
                    if _written:
                        # The script becomes the file's PROCEDURE. Only
                        # `run_python` has one: `write_file` puts bytes the model
                        # typed straight onto disk, and re-running a literal is
                        # not a verification of anything — so it is recorded with
                        # an EMPTY procedure, which `verify` refuses.
                        #
                        # Recorded rather than skipped, because the record is
                        # also what INVALIDATES the path's previous verdict. A
                        # file built by an honest script kept its pass when the
                        # model later overwrote it by hand: the replayer was
                        # never told the bytes had changed, and the stale pass
                        # then licensed every figure read out of the new ones.
                        self._replayer.remember_procedure(
                            _written,
                            str(action.get("code") or "") if tool == "run_python" else "",
                            i)
                        # A DECLARED OUTPUT IS GROUNDED HERE, not one step later.
                        #
                        # MEASURED, DABstep 1273/1871/2697: three runs, twenty
                        # steps each, ZERO grounded tool calls and an empty
                        # ledger every time. Every route built for them ends in
                        # "...then read the file back with a grounded tool", and
                        # that extra step is the one no run ever takes. Five
                        # rounds of saying it differently changed nothing.
                        #
                        # So the harness does the conversion instead of asking
                        # for it. A script that NAMES its output has already
                        # said which file carries the answer, and `replay` can
                        # settle it now: re-run over the user's originals, check
                        # it reproduces AND that the data took part. Nothing is
                        # admitted that would not have been admitted a step
                        # later -- the same verdict, asked at the moment the
                        # file appears rather than waiting to be asked.
                        # EVERY DATA FILE THE SCRIPT WROTE, not only a declared
                        # one.
                        #
                        # MEASURED: with `output_path` offered in the schema,
                        # 1273 used it and answered for the first time in six
                        # runs -- and 1871 and 2697 ignored it and grounded
                        # nothing, exactly as they ignored five earlier rounds
                        # of advice. Every round that depended on the model
                        # choosing the grounded route has failed for some runs;
                        # every round where the harness did the work itself has
                        # held. So the choice is removed: a script that writes a
                        # data file has produced something citable, and the
                        # harness settles whether it is citable without being
                        # asked.
                        #
                        # `verify` caches per path, so a file read back later
                        # costs nothing more, and a script writing several files
                        # is judged once per file rather than once per mention.
                        for _out in (_written if tool == "run_python" else []):
                            if str(_out).lower().endswith(_SKIPPED_FOR_REPLAY):
                                continue
                            _v = self._verify_replay(_out)
                            if _v is not None and getattr(_v, "admissible", False):
                                self.ledger.add(Evidence(
                                    kind=EvidenceKind.REPLAYED_DERIVATION,
                                    content=f"{pathlib.Path(str(_out)).name}: {observation}",
                                    ref_id=f"step-{i}:run_python",
                                    meta=_v.as_meta(),
                                ))
                                # Held in a local: `step` does not exist yet at
                                # this point in the loop, and reaching for it
                                # here raises NameError on the first run that
                                # declares an output -- which is every run this
                                # change exists to help.
                                _declared_kind = (
                                    EvidenceKind.REPLAYED_DERIVATION.value)
                        # WHERE THE FILE ACTUALLY WENT. `readBackAs`, for the
                        # run_python lane.
                        #
                        # The sandbox runs with cwd = the workspace ROOT
                        # (`sandbox.py`, `cwd=str(self.workspace_path)`), so
                        # `to_csv('derived_fees.csv')` lands BESIDE `data/`,
                        # while every input the run was handed lives INSIDE it.
                        # Nothing reported the asymmetry: the observation is the
                        # script's stdout, and `ExecutionResult.artifacts` lists
                        # `plots/*.png` only. So the model wrote a file, saw
                        # only its own print(), and asked for the one spelling
                        # it had ever been shown — `data/derived_fees.csv`.
                        #
                        # MEASURED, DABstep 2581: steps 9 (inspect_rows), 10
                        # (transform_data) and 12 (profile_dataset) all died
                        # "dataset path does not exist" on that guess before
                        # step 16 tried the root and found it. Three steps for a
                        # fact the harness had in `_written` the whole time.
                        #
                        # Same treatment as `transform_data`'s `readBackAs`, and
                        # the same reason: the side that wrote the file is the
                        # only one that knows where it went, so telling the
                        # caller is its job — not the model's to infer.
                        if tool == "run_python" and _written:
                            _rels = sorted(
                                _relative_to_workspace(self.project_id, _p)
                                for _p in _written
                            )
                            self._step_produced.extend(_rels)
                            # ponytail: first 12, so a script that writes a
                            # thousand shards cannot eat the observation. The
                            # full list is on `step.produced` either way.
                            _shown = ", ".join(repr(r) for r in _rels[:12])
                            if len(_rels) > 12:
                                _shown += f" (+{len(_rels) - 12} more)"
                            observation = (
                                f"{observation}\nFILES THIS SCRIPT WROTE: {_shown}\n"
                                "Those are workspace-relative — pass THEM verbatim to "
                                "path/dataset_path in later steps. A script's working "
                                "directory is the workspace ROOT, so a bare filename "
                                "lands beside data/, not inside it; prefixing 'data/' "
                                "names a file that does not exist.\n"
                            )
                # An escalation rides along with whatever happened. It is
                # appended, not substituted: the tool's own error is the thing
                # the model has to act on, and this only says it is circling.
                if recovery.note and not ok:
                    observation = f"{observation}\n\n{recovery.note}"

            # AN INFERENCE IS NEVER SILENT. The harness ran a tool the action
            # did not name, so it says which and why -- a run whose transcript
            # shows a `transform_data` step for an action with no `tool` key is
            # unreadable afterwards, and the model needs to know its output was
            # malformed or it will keep emitting it.
            # TWO PRODUCERS, AND THE NOTICE TOLD ONE STORY. `_tool_from_args`
            # fires when the action named NO tool; `_tool_that_can_run` fires
            # when it named one that could not run. Both set `inferred_tool`,
            # and the single note said "your action named no `tool`" for both —
            # so a model that HAD named one was told it had not, on exactly the
            # step where knowing WHICH name was overridden is the whole point.
            if inferred_tool and replaced_tool:
                observation = (
                    f"NOTE — you asked for `{replaced_tool}`, which cannot run as "
                    "called this turn: it is not offered this turn, or an argument "
                    f"it requires is missing. Your payload also names `{inferred_tool}`, "
                    "and your remaining arguments are a complete "
                    f"{inferred_tool} call, so it was run as {inferred_tool}. Put the "
                    "tool name in `tool` next time — this only works while exactly "
                    "one reading fits.\n\n"
                ) + observation
            elif inferred_tool:
                observation = (
                    f"NOTE — your action named no `tool`. Its arguments fit "
                    f"{inferred_tool} and no other tool, so it was run as "
                    f"{inferred_tool}. Include `tool` next time: an action whose "
                    "arguments fit two tools cannot be run at all.\n\n"
                ) + observation
            # A FAILED STEP IS TOLD WHERE THERE IS SOMEWHERE TO GO.
            #
            # The ONLY place the route reaches the model, and it is a turn that
            # had already failed -- so it costs nothing on the turns that work
            # and it is not a seventh sentence of standing advice. The prompt
            # is untouched: `plan_progress` already renders every pending step
            # every turn, and a run that ignores that will ignore an eighth
            # rendering of it. What this adds is the one fact that block cannot
            # carry -- that the capability is reachable RIGHT NOW, on the turn
            # the model just spent on something that did not work.
            #
            # MEASURED, BUILD_EVAL Finding 4: a run spent 8 steps repeating one
            # call against a filename that was not there, `capability_
            # unavailable` then `RefusedAsFutile` four times, while its plan's
            # own first step was reachable on every one of those turns. Both
            # refusal paths converge here, which is why it is here and not
            # inside either branch.
            if not ok and self.route and tool != self.route["action"]:
                # NAMED FOR WHAT IT IS. A planless bootstrap route has no plan
                # step, and interpolating the missing number produced "planned
                # step None", which is both false and the kind of sentence a
                # reader stops trusting the rest of.
                where = (f"planned step {self.route['planStep']} "
                         f"({self.route['action']})" if self.route.get("planStep")
                         else self.route["action"])
                observation = (
                    f"{observation}\n\nSTILL OPEN: {where} is "
                    f"available on this turn. {self.route['purpose']}".rstrip()
                )
            step = Step(
                index=i, thought=thought, tool=tool,
                args={k: v for k, v in action.items() if k not in ("thought", "tool")},
                observation=observation, ok=ok,
                duration_sec=time.perf_counter() - started, error_class=error_class,
            )
            if _declared_kind:
                # Set once `step` exists. The evidence was already admitted
                # above; this only labels the step that produced it.
                step.grounding_kind = _declared_kind
            elif ok and tool == "list_files":
                # `_dispatch` records a narrowed WORKSPACE_INVENTORY evidence row
                # for file presence/absence. Label the producing step too, so the
                # run graph/UI do not show an evidence-producing observation as
                # grounding=None.
                step.grounding_kind = EvidenceKind.WORKSPACE_INVENTORY.value
            # None on a step nothing watched; a Check on every step that was.
            step.provenance = _prov
            # Same reason it is applied here and not in the constructor: the
            # dispatch has to have run first.
            step.produced = list(self._step_produced)
            # Set here for the same reason `produced` is: the dispatch and the
            # recovery verdict both have to have happened first.
            step.options = _recovery_options
            result.steps.append(step)
            # Mirrored for `_next_action`, which builds the next prompt and has
            # no handle on `result`. Same list object, so it cannot drift.
            self._steps_so_far = result.steps
            # WHAT THE TOOL SAID, before the harness says anything about it.
            #
            # Everything below may append advice to `observation` — a deadlock
            # note, a nudge — and the ledger add further down records the
            # observation as EVIDENCE. Without this line the harness's own prose
            # enters the ledger as a measurement, which is both a grounding hole
            # (a figure quoted in a note could be cited as measured) and a
            # feedback loop: the note made an otherwise-identical profile
            # distinct, that counted as progress, and the progress extended the
            # ceiling of the run the note was complaining about. Measured: a
            # re-profiling run climbed 8 -> 80 that way.
            measured = observation
            # DID THIS STEP LEARN ANYTHING? The same question `recovery` asks
            # of a failed call, asked of a successful one.
            #
            # `result.steps[:-1]`: this step is already appended, and compared
            # against itself every observation is a repeat of itself.
            #
            # BOTH CONSTANTS ARE PASSED, NOT IMPORTED THERE. They are this
            # module's facts — how much of an observation the model is handed,
            # and how many turns it keeps — and they are precisely what makes
            # "you already have this" true or false. `recovery` holding its own
            # copy would be a second definition of a prompt shape it cannot
            # see, drifting the moment either is tuned.
            #
            # To `history`, never to `step.observation`, for the reason the
            # block below gives — plus one of its own: the observation is the
            # tool's real output and must arrive intact, or the model reads a
            # blanked result as a request that failed and retries it.
            # THE CALL ITSELF MOVED DOWN, past the grounding block, and the
            # reason is that it was comparing two different things.
            #
            # It hashed `measured` -- the raw observation, captured HERE -- and
            # compared it against `result.steps[:-1]`'s `.observation`. For
            # `run_python` those are not the same string: sixty lines below,
            # `step.observation` becomes `step.observation[:room] + note`, and
            # `_ground_sandbox_result` returns a non-empty note on EVERY path.
            # So the current step's key was built from the body alone and every
            # prior step's from body-plus-note, the two could never hash equal,
            # and for `run_python` the restatement check ran on every step and
            # was **structurally unable to fire** -- computed and discarded,
            # this file's dominant defect class, in the function that exists to
            # catch a repeated step. MEASURED: three identical scripted
            # `run_python` steps and no prompt in the run carried the note; the
            # read_file case passed throughout, which is what hid it.
            #
            # `step.observation` is what a prior step carries, so it is what
            # this step must be judged as. See `test_the_loop_sees_a_repeated_
            # script_too`, whose strict xfail this deletes.
            # The workspace files follow the conversation, not the run
            # boundary. `persist` is a no-op unless something changed, so this
            # costs nothing on the steps that taught the graph nothing.
            self.graphs.persist()

            # Only successful observations from tools that MEASURE something
            # become grounding evidence. Every successful observation used to
            # qualify, including read_file — so the agent could write a figure
            # into a file, read it back, and cite its own text as measurement:
            #   write_file("notes.md", "r = 0.9412") ; read_file("notes.md")
            # grounded the claim "the correlation is 0.9412". The ledger records
            # that bytes appeared, so the tools that can make bytes appear
            # without measuring anything must not feed it.
            _provenance_note = ""
            # THE DOCUMENT REACHES THE DOCUMENT ROUTE THROUGH THE DOOR THE
            # MODEL ACTUALLY TOOK. Measured in the field: a run grepped 133
            # documents, found the one line holding the answer, opened it with
            # `read_file`, had the figure in its observation — and filed
            # `ungrounded` with an empty ledger, because the only reader whose
            # output is certified is the one it did not call. The offer told it
            # which door to use. It read that and chose the other one.
            #
            # An ALIAS at dispatch was the obvious shape and it was measured
            # instead of assumed. It loses twice. `extract.read_document` on a
            # text document returns `textPath` == THE SOURCE, so the
            # `read_document` branch below tells the model, verbatim, to emit
            # `{"tool": "read_file", "path": "<the same file>"}` — the exact
            # call an alias rewrites back into `read_document`, a door that
            # leads to itself. And its observation is a 1,200-character
            # PREVIEW: measured on a 3,527-character note, `read_document`'s
            # observation does not contain the figure and `read_file`'s does,
            # so the alias would have banked evidence that omits the answer.
            # `BUILD_TEXTDOC` §4 puts that at 84% of individual figures.
            #
            # So the CALL is left exactly as it is — same tool, same bytes,
            # same observation, `offset` paging intact — and only its WORTH is
            # decided afterwards, by what was read rather than by which door
            # read it.
            _grounds_as = _GROUNDING_TOOLS.get(tool)
            # `ok` FIRST: `_tainted_source` is bound inside the executing
            # branch and carries from the previous iteration on a refused step.
            # AND `not _tainted_source` DECLINES RATHER THAN REFUSES. A run
            # that wrote a `.md` and read it back gets the silent, unannotated
            # read it gets today — no evidence row, no laundering notice —
            # because `write_file("n.md","r = 0.94"); read_file("n.md")` must
            # stay worth exactly nothing, and because a run re-reading its own
            # worklog has done nothing wrong and should not be told it has.
            if ok and _grounds_as is None and not _tainted_source:
                _grounds_as = _document_read_kind(tool, action.get("path"))
            if ok and _grounds_as is not None:
                # LINEAGE, NOT JUST CONTAINMENT. `resolve_in_project` asks
                # whether a path stays inside the project; it never asks who
                # wrote the file. Admission by tool name alone let a script
                # write a CSV and a grounded tool read it back as a measurement
                # — the write_file->read_file hole reopened with a different
                # key, and this time the reading tool is in _GROUNDING_TOOLS by
                # design. Measured on DABstep 1464: a 50-row intermediate the
                # model invented, reported downstream with checksums.
                #
                # The refusal goes to `history`, never to `step.observation`:
                # this step's tool is IN `_GROUNDING_TOOLS`, so `_partial_answer`
                # would quote whatever is on its observation to the user under
                # "Everything below was MEASURED by the harness".
                if _tainted_source:
                    # ONE QUESTION BEFORE THE REFUSAL: does the procedure that
                    # made this file reproduce from the user's originals? If it
                    # does, the figure follows from the data rather than from
                    # the model, and it grounds at its own tier carrying the
                    # script. If it does not, the refusal stands.
                    #
                    # Asked through `_provenance`, which is the SAME call
                    # `_execute` made about this step when it admitted or
                    # dropped the tool's own measurements. Two admission points
                    # deciding separately is how this step came to refuse a read
                    # and certify a ranking over the same file.
                    _admit, _verdict = self._provenance(action)
                    if _admit:
                        self.ledger.add(Evidence(
                            kind=EvidenceKind.REPLAYED_DERIVATION,
                            content=measured,
                            ref_id=f"step-{i}:{tool}",
                            meta=_verdict.as_meta(),
                        ))
                        step.grounding_kind = EvidenceKind.REPLAYED_DERIVATION.value
                        _provenance_note = (
                            "REPLAYED: the harness re-ran the script that produced "
                            f"'{self._named_source(action)}' over only the original "
                            "files and got the same result, so figures read from it "
                            "may be cited. The procedure is YOUR analysis and is "
                            "recorded with the evidence — say what you computed, not "
                            "merely what it came to.")
                    else:
                        self._refused_grounding.add(i)
                        _provenance_note = self._laundering_refusal(
                            tool, self._named_source(action))
                        if _verdict is not None:
                            _provenance_note += f"\nWHY NOT: {_verdict.detail}"
                        logger.info("refused to ground %s on model-authored %s",
                                    tool, self._named_source(action))
                else:
                    self.ledger.add(Evidence(
                        kind=_grounds_as,
                        # `measured`, never `observation`: see where captured.
                        content=measured,
                        ref_id=f"step-{i}:{tool}",
                    ))
                    step.grounding_kind = _grounds_as.value
                    # ONLY THE PROMOTED DOOR EXPLAINS ITSELF. A `read_document`
                    # step needs no notice — the model asked for the reader
                    # whose output it knows is citable.
                    if tool not in _GROUNDING_TOOLS:
                        _provenance_note = _DOCUMENT_READ_NOTE
            elif ok and tool == "run_python":
                # The one honest route from a model-authored script to the
                # ledger: a result block, re-derived from the raw file by a
                # channel that never saw it, admitted only on agreement.
                _kind, note = self._ground_sandbox_result(measured, i)
                # NEVER DOWNGRADE A LABEL ALREADY EARNED. A declared
                # `output_path` is grounded when the file appears, and this
                # branch runs afterwards: assigning its None over that told the
                # API and the UI the step measured nothing, while the ledger
                # held the evidence. The two disagreeing is the defect, and the
                # ledger is the one that is right.
                if _kind or not step.grounding_kind:
                    step.grounding_kind = _kind
                # THE NOTE IS RESERVED FOR, NOT APPENDED AND HOPED FOR.
                #
                # This was `(observation + note)[:MAX_OBSERVATION_CHARS]`, which
                # drops the note entirely once the script's own stdout reaches
                # the cap — and that is exactly the run that needs it. A long
                # script is a script that computed a lot of figures, and the
                # note is the only thing telling the model none of them can be
                # cited.
                #
                # MEASURED, alpha 02A: step 4 printed exactly 6000 characters,
                # the cap, and carried NO grounding line; step 8 printed 3,709
                # and carried one. The run then reported forty figures out of
                # step 4 and was filed UNCERTIFIED on twenty-two blocking
                # numeric verdicts, having never been told at the time that
                # they were ungrounded. The warning was computed and thrown
                # away by a slice.
                #
                # The body is what gets shortened, because the body is the
                # model's own output and the note is the harness's verdict on
                # it.
                room = max(0, MAX_OBSERVATION_CHARS - len(note))
                step.observation = step.observation[:room] + note

            # Emitted AFTER the grounding verdict is stamped on the step: the
            # streamed and persisted copies must carry the same groundingKind
            # the in-run ledger acted on, or a later reader re-derives it from
            # the tool name and gets `run_python` wrong in both directions.
            self._emit_step(step)

            # PERSISTED AS IT HAPPENS, not at the end: the run that most needs
            # its record is the one that dies before reaching the return.
            #
            # AND AFTER THE GROUNDING VERDICT, which is what the comment above
            # `on_step` has always claimed for "the streamed and PERSISTED
            # copies" and what the code did not do. MEASURED, and it is the
            # whole `evidence` field of every agent run: `save_run_graph` writes
            # a node's `attrs` ONCE, by the first observation, and this call sat
            # ~200 lines earlier than `step.grounding_kind` is assigned -- so
            # the attr was written empty and could never be filled afterwards.
            # Every agent run in the graph reported that it grounded nothing
            # while its own `steps` row said `groundingKind='dataset_profile'`.
            # Standing Order 2: the comment was the specification and the code
            # had drifted.
            #
            # NOT PATCHED FROM THE STEPS TABLE, which was the other option: one
            # fact with two sources is this project's dominant defect class, and
            # the ordering is the source.
            _run_graph.record_agent_step(self.run_id, self.project_id, step,
                                         scope=self.scope,
                                         dataset_path=self.dataset_path or "")

            # AND THE ROW, ON THE SAME BEAT AND FOR THE SAME REASON. `on_step`
            # above is the API route's OPTIONAL callback, and
            # `store.append_step` was called from `api/workflows.on_step` and
            # from nowhere else -- so a run driven straight through this loop
            # (every benchmark script, every field task, every direct caller)
            # persisted no `steps` rows at all. Measured on the live store: 16
            # rows across 4 runs of 96. A run with no rows hands the next run
            # an empty evidence index, so the durability half of the
            # model-switch claim was false for exactly the runs every field
            # measurement is taken on.
            #
            # THE WRITER IS `_persist_step` AND THIS IS NO LONGER ITS ONLY
            # CALLER. It said "the one place BOTH execution paths pass through"
            # and that was true of the two paths this branch holds and false of
            # the loop: `_refused_turn` `continue`s before reaching here, so 0
            # of 426 live rows carried a `RefusedBeforeExecution`. See the
            # writer's docstring and `_refused_turn`'s.
            self._persist_step(step)

            # MOVED DOWN WITH THE RECORD, so a run stopped here still leaves a
            # graph node and a streamed step for the turn that stopped it. Safe
            # to move past the grounding block: a `RefusedAsFutile` step has
            # `ok` False, and every branch of that block is gated on `ok`.
            if error_class == "RefusedAsFutile":
                futile_same_tool = [
                    s for s in result.steps
                    if s.tool == tool and s.error_class == "RefusedAsFutile"
                    and "DIFFERENT ways this run" in str(s.observation or "")
                ]
                if len(futile_same_tool) >= 2:
                    # WHETHER ANYTHING WAS LEFT, ON THE RECORD.
                    #
                    # `recovery.exhausted` is the function whose docstring asks
                    # "May this run be given up?" and it has ZERO production
                    # callers; this door answers the same question from a step
                    # count and a substring of the harness's own prose.
                    # MEASURED on the live store over the 8 runs whose output
                    # node says `futile_loop*`: re-running the harness's own
                    # option search against each run's recorded graph returns
                    # 1-3 routes on 8 of 8, and an adjacent tool named by the
                    # refused tool's OWN registration on 7 of 8 -- so
                    # `exhausted()` is False on every one of them. Six of the
                    # eight partial reports then told the reader the harness
                    # had no next action it could derive.
                    #
                    # QUOTED, NOT RE-DERIVED. `_recovery_options` is the tuple
                    # `recovery.assess` returned for THIS call, bound at the
                    # top of this iteration and already on `step.options`.
                    # Re-deriving it here would be a second opinion about one
                    # fact, which is the rule `Step.options` states for itself.
                    #
                    # THE CONTROL FLOW IS DELIBERATELY UNCHANGED. The refusal
                    # is what stops the doomed CALL; this door stops the RUN,
                    # and whether a run may keep going while routes remain is a
                    # budget decision with measured history on both sides. All
                    # that changes is that the stop says which of the two
                    # states it was in -- and `store.finish_run` puts
                    # `stopped_detail` into `runs.error`, which
                    # `run_ledger.render_run_status` already prints into the
                    # next chat turn, so this reaches a reader.
                    _left = tuple(_recovery_options)
                    if _left and i + 1 < self.max_steps:
                        history.append(
                            "That route is blocked, but the run is not exhausted. "
                            "Use a different available option now instead of repeating "
                            f"{tool}: " + "; ".join(str(o) for o in _left[:4])
                        )
                        continue
                    detail = (
                        f"{tool} was refused as futile {len(futile_same_tool)} times after "
                        "the harness had already shown why that route could not work. "
                        "No alternate recovery route remained on this step, so the run "
                        "stopped rather than repeating the same dead end."
                    )
                    if not self._finish_partial(result, detail, "futile_loop"):
                        result.stopped_reason = "futile_loop"
                        result.stopped_detail = self._empty_handed(detail, result.steps)
                    break

            if ok:
                self._mark_plan_step(tool, i)

            # WHAT HAS THIS RUN GOT TO SHOW? Asked every step, from the
            # structures the run already keeps — a second record of its own
            # progress would be one more thing to fall out of step with it.
            #
            # AFTER the ledger and the grounding block above, not before. Taken
            # first, the snapshot could not see the evidence THIS step had just
            # produced, so a script-only run that finally emitted an admissible
            # result block was judged on the window that preceded it — and could
            # be CUT on the exact step it started working.
            _progress_window.append(_budget.snapshot(self))
            _decision = _budget.reconsider(
                cap=self.max_steps,
                step_index=i + 1,
                steps=result.steps,
                now=_progress_window[-1],
                window_start=_progress_window[-min(len(_progress_window), _budget.WINDOW + 1)],
                since_change=_since_change,
                last_nudge=_last_nudge,
            )
            # THE NOTE GOES TO `history`, NEVER TO `step.observation`.
            #
            # `step.observation` is the TOOL'S output. It feeds the evidence
            # ledger, `on_step`, the persisted step, and `_partial_answer` —
            # which quotes it to the user under "Everything below was MEASURED
            # by the harness". Harness prose belongs in none of them, and this
            # round already shipped one bug from putting it there. The note's
            # only real audience is the model, and the model reads `history`.
            _budget_note = ""
            if _decision.changed:
                logger.info("step ceiling %d -> %d: %s",
                            self.max_steps, _decision.cap, _decision.reason)
                self._budget_notes.append(_decision.reason)
                _since_change = _progress_window[-1]
                widened = _decision.cap > self.max_steps
                self.max_steps = _decision.cap
                if widened:
                    # THE OTHER CEILING HAS TO MOVE TOO. `budget_for_steps`
                    # exists precisely to stop two ceilings on one run
                    # disagreeing about how big the run is — its docstring says
                    # "the smaller one silently decides, and `max_steps` stops
                    # meaning what it says". Raising the step ceiling without
                    # this reintroduced that defect: the run would be told "the
                    # ceiling goes to 46" and then stopped at `budget_exhausted`
                    # by a token budget sized for 25. The call ceiling moves for
                    # the same reason.
                    self._raise_funding()
                    # AND THE LAST-STEP NOTICE IS NO LONGER TRUE. A run told
                    # "this is your last step" and then handed more steps was
                    # lied to in the one message meant to make it conclude —
                    # the fault `_deadlock_note` names in its own header
                    # ("OUT OF ROAD on a run that still has twenty steps is a
                    # false statement"). Clearing the flag costs nothing and
                    # lets the real last step announce itself, which is the
                    # only way "last" can stay a fact on a MOVABLE ceiling.
                    # The token door shares the flag and is unaffected: its
                    # window re-opens on the next step's own headroom read.
                    self._told_last_step = False
                # A CUT IS A DEADLOCK, and a deadlock is where `moonshot`
                # earns its place: the engine that only speaks once every
                # conventional path is closed. Engaged, it hands the run a
                # reframe to spend its remaining steps on. Declining, it
                # returns the untried paths — which is the honest answer to
                # "why can you not answer this", addressed to the user.
                if not widened:
                    _budget_note = self._deadlock_note(objective, _decision)
            elif _decision.nudge:
                # A WHOLE WINDOW WITH NOTHING TO SHOW, and no failure to blame
                # it on. The per-step grounding note has already said "this
                # script's output is your word, not a measurement" on every one
                # of these steps and been ignored; saying it a ninth time in the
                # same voice is not the fix. This is the same deadlock note the
                # cut uses, because it is the same situation seen from the other
                # side — and `_last_nudge` keeps it to once a window.
                _last_nudge = i + 1
                self._budget_notes.append(_decision.reason)
                _budget_note = self._deadlock_note(objective, _decision)

            # THE EXACT STRING THAT WENT INTO THE TURN, kept so `demote_finished_reads`
            # can find it again and swap it for an excerpt.
            #
            # NOT RE-DERIVED THERE, and that is the point. `delivered` is pure,
            # but its `cap` comes from `observation_cap(self._window_tokens())`
            # and the window is probed from the live client, so a second call on
            # a later turn can return a different cut — and a compactor that
            # cannot locate the body silently stops saving anything. The other
            # route, matching the entry by position, is already wrong: `history`
            # takes appends that are not steps (the last-step notice, the gate
            # refusals), so index N of one list is not index N of the other.
            # DID THIS STEP LEARN ANYTHING? Computed here, on the SAME string
            # a prior step carries -- see the note at `measured` above.
            _restated_note = (
                _recovery.restated(
                    tool, step.observation, result.steps[:-1],
                    cap=MAX_OBSERVATION_CHARS, window=_HISTORY_KEEP,
                ) if ok else "")
            _delivered_body = delivered(
                step.observation, tool, int(action.get('offset') or 0),
                str(action.get('path') or ''),
                cap=observation_cap(self._window_tokens()))
            self._delivered_bodies[i] = _delivered_body
            history.append(
                f"[step {i}] {tool}\nthought: {thought}\nresult ({'ok' if ok else 'FAILED'}):\n"
                # The offset this read STARTED at, so the cut can name where the
                # next one begins rather than where this window ends.
                f"{_delivered_body}"
                + (f"\n\n{_provenance_note}" if _provenance_note else "")
                + (f"\n\n{_restated_note}" if _restated_note else "")
                + (f"\n\n{_budget_note}" if _budget_note else "")
            )
        else:
            # THE HARD CEILING. Reached only when `self.max_steps` was raised
            # past `step_budget.HARD_CEILING` by a caller — the loop is bounded
            # by the hard limit whatever the movable one says, so this is the
            # bound that actually stopped the run and the one the write-up
            # names.
            self._settle_at_ceiling(result, _budget.HARD_CEILING)

        # Real accounting from the shared ledger, scoped to this run. Budget has
        # no snapshot(); a hasattr guard here would have silently reported {}.
        # `stopped_detail` is a separate field precisely so this line cannot
        # destroy it, which is what happened when the note lived in `usage`.
        # The shadow workspace was scratch space for verifying a procedure, and
        # every verdict it produced is already cached on the replayer. Left
        # behind it is a `proj-xxx__replay` directory beside every project that
        # ever grounded a derivation — not dangerous, since each replay wipes
        # and rebuilds before use, but clutter nobody would recognise. Never
        # raises: this runs on the way out.
        self._replayer.cleanup()
        result.gate_refusals = self._gate_refusals
        # HOW MUCH THIS RUN ACTUALLY MEASURED, carried out because nothing else
        # could: the ledger lives on the loop and dies with it, so a reader of
        # the persisted run could not tell a run that grounded twenty things
        # from one that grounded none. `run_health` needs it and so does anyone
        # deciding whether a partial result is worth reading.
        # `items` IS A PROPERTY. It was called -- `len(self.ledger.items())` --
        # which raises TypeError, and the broad `except` below turned that into
        # a permanent, plausible zero. MEASURED on DABstep 18: a run that used
        # `profile_dataset`, `screen_leakage` and `transform_data` reported
        # `evidence_count: 0` and `answer_certified: true`, which reads as a
        # certified answer resting on nothing.
        #
        # -1, not 0, when the count cannot be taken. "I could not count" and
        # "there was nothing" are different facts and this record has paid for
        # collapsing that distinction before.
        try:
            result.evidence_count = len(self.ledger.items)
        except Exception:  # pragma: no cover - a count is never worth the run
            logger.warning("could not count the evidence ledger", exc_info=True)
            result.evidence_count = -1
        # AND WHAT THE GATES CONCLUDED, which lived only on the loop. Taken on
        # the way out rather than periodically: nothing resumes a run mid-flight
        # today, and a snapshot written every step would be a cost paid on every
        # step for a reader that does not exist yet. The shape is what matters
        # now -- `RunState.snapshot` derives its contents from the scope
        # categories, so a field added later is carried without anyone
        # remembering to add it here.
        try:
            from app.engines.llm_factory import quarantined_endpoints

            self._quarantined_endpoints = list(quarantined_endpoints())
        except Exception:  # pragma: no cover - routing is never worth the run
            logger.debug("could not record the routing quarantine", exc_info=True)
        try:
            result.state = self.state.snapshot()
        except Exception:  # pragma: no cover - a snapshot is never worth the run
            logger.debug("could not snapshot the run state", exc_info=True)
        if result.answer is None and self._refused_finish is not None:
            # The run died before the model could revise a refused answer. Report
            # it FLAGGED — gate.safe False, blocking verdicts attached, confidence
            # 0.0 — rather than dropping it: the API persists `result.answer` as
            # the run's finding, so returning None here deleted the blocked answer
            # and the gate row that explained why it was blocked. `stopped_reason`
            # is untouched, so this can never be mistaken for a finished run and
            # `completed` still refuses to promote it to a pipeline.
            refused_answer, refused_gate = self._refused_finish
            result.answer = refused_answer
            result.gate = refused_gate.to_dict()

        # THE ONE PLACE EVERY DOOR ROUTES THROUGH. `finish`, `unanswerable`, the
        # step ceiling, the token budget and a provider dropping out all arrive
        # here, and the three measured instances of this defect came out of
        # three different ones — so a hook on the abstention branch would have
        # covered one of them. AFTER the gate is set, never before: the gate
        # judges the model's claims, and a harness block is not one.
        try:
            unreported = self._unreported_output(result)
        except Exception:  # pragma: no cover - never worth the run
            logger.debug("could not report the run's unread output", exc_info=True)
            unreported = ""
        if unreported:
            result.answer = (result.answer or "") + "\n\n---\n" + unreported

        # COMPUTED SIX TIMES, DELIVERED ZERO TIMES. A conditioning/reversal
        # pass runs unasked inside `test_hypothesis` and it works: across the
        # four BLADE artifacts at `e3feaa3` it printed six REVERSAL verdicts
        # into step observations and reached zero answers. An observation is
        # model context and nothing else, so whether a robustness finding ever
        # reached a reader depended on the model choosing to copy it out --
        # the charter's own reject condition, "depends on one LLM behaving
        # nicely", sitting inside the check meant to defend against it.
        #
        # `conclude.from_robustness`, NOT `sensitivity.report()`. The patch
        # specified in `tests/test_robustness_reaches_the_answer.py` names the
        # raw renderer, and that spec was overtaken by a measurement taken
        # after it was written: BUILD_CONCLUDE §2 put `sensitivity.report()`
        # through this run's own gate at 6 claims, 2 BLOCKING, because it
        # prints a refit COUNT that no observation carries. The conclusion
        # quotes the same verdict word and moves that figure out of the prose,
        # so what the reader is shown is a block this gate certifies. Wiring
        # the renderer would have shipped harness-authored text that our own
        # verification panel marks unsupported -- which `walkforward` and
        # `reproduce` already do, and which is the defect, not the precedent.
        #
        # Like `_unreported_output` above: blocks nothing, certifies nothing,
        # changes no stop reason, and runs AFTER the gate for the same reason.
        # KEPT, NOT REBUILT. `.statement` used to be taken off each conclusion
        # here and the CONCLUSION ITSELF dropped one expression later -- and 68
        # lines below, `partial_report.build` was called without the
        # `conclusions=` argument it declares, so the report's three conclusion
        # branches (`_established`'s verdicts, `_open`'s caveats, `_open`'s
        # unsettled line) ran over an empty tuple on every run this system has
        # ever done. The objects were already in hand at the moment the call
        # that needed them was made.
        #
        # A SECOND CONSTRUCTION WOULD BE THE COPY THAT DRIFTS: building them
        # again at the call site means two places decide which tests have a
        # robustness block and which ledger judges their figures, and this
        # codebase has paid for that shape at least six times. One list, built
        # once, read twice.
        conclusions: list[Any] = []
        try:
            from app.engines import conclude as _conclude

            self._emit_phase("concluding")
            conclusions = [
                _conclude.from_robustness(t["robustness"], self.ledger)
                for t in self.tests_run if t.get("robustness")
            ]
            robustness_blocks = [c.statement for c in conclusions if c.statement]
        except Exception:  # pragma: no cover - never worth the run
            logger.debug("could not report the run's robustness verdicts", exc_info=True)
            robustness_blocks = []
        if robustness_blocks:
            result.answer = ((result.answer or "") + "\n\n---\n"
                             + "\n\n".join(robustness_blocks))

        result.usage = LEDGER.totals(self.scope).as_dict()
        if result.stopped_detail:
            # The API reads `usage["note"]` for its error frame's `detail`. The
            # note used to be written there and then destroyed by this very
            # assignment, so `detail` was always null. Merged rather than
            # overwritten: the accounting and the reason are both true.
            result.usage["note"] = result.stopped_detail
        result.pre_registration = self.pre_registration_report()
        result.divergence = self.divergence_report(result.steps)
        result.route_log = list(self._route_log)
        # THE DECLARED BINDINGS, settled at the ONE return, for the same reason
        # `record_result` is here: every door -- finished, uncertified,
        # unanswerable, the ceiling, a spent budget -- closes the durable
        # record the same way. Computing it in the finish branch would file
        # bindings for the answers that got past the gate and none for the
        # answers that did not, which is precisely the population a validity
        # rate needs both halves of.
        result.bindings = self._declared_bindings(result.answer or "")
        # DID THIS ANSWER THE QUESTION THAT WAS ASKED, as distinct from "is this
        # number real", which `gate` above already answers.
        #
        # **IT RETURNS FINDINGS AND IT BLOCKS NOTHING.** `answer`, `gate`,
        # `stopped_reason`, `run_status` and `completed` are all settled by the
        # time this line runs and none of them is touched below it. A VIOLATED
        # slot is an input to the relevance gate and to a badge; it is not a
        # veto, and it must not become one in the round that first computes it.
        #
        # THE MEASURED REASON, and it is not caution. `objective._phrase_covered`
        # needs words of four characters or more, so a three-character column
        # name reads as uncovered on a run that used it on every step. A veto
        # here would refuse a correct answer over the LENGTH of a column name.
        # The rate comes first; the gate comes after somebody holds the rate --
        # the same discipline `_declared_bindings` states for `slotVerified`.
        #
        # AT THE ONE RETURN, beside `bindings`, for the reason `bindings` is
        # here: every door -- finished, uncertified, unanswerable, the ceiling,
        # a spent budget -- must file the same row, or a rate computed off this
        # field is measured over the answers that got past the gate only.
        try:
            checks = _objective.check(
                self._objective_contract or _objective.unparsed(objective),
                result.answer or "",
                run_terms=self._run_terms(result.steps),
                # BUILD_SELECTMEASURE §7 Edit 1 and BUILD_AGGCHECK §6 Edit 1,
                # both landed. Without these two the arithmetic family is inert
                # in production -- `objective.py` reads nothing on purpose, so
                # the CALLER selects the evidence, and until this round nothing
                # did. Field t5h reported BOTH slots UNCHECKED for exactly that
                # reason: "no cited observation was supplied".
                cited=self._cited_observations(result.gate),
                sources=self._source_profiles(),
            )
            result.objective = {
                "contract": (self._objective_contract.to_dict()
                             if self._objective_contract is not None else None),
                "checks": [{"slot": c.slot, "status": c.status, "detail": c.detail}
                           for c in checks],
                "violations": [c.slot for c in _objective.violations(checks)],
            }
        except Exception:  # pragma: no cover - a finding is never worth the run
            logger.debug("could not check the answer against the contract", exc_info=True)
        # DID THE ANSWER CALL THIS FIGURE BY ITS OWN NAME. Distinct again from
        # both lines above: `gate` asks whether the number is real and
        # `objective` asks whether it answers the question — neither asks
        # whether the NOUN attached to it is the noun the harness recorded for
        # it. When `_adjusted_note` fits a second model the run did not ask
        # for, the answer holds two readings of one association and may quote
        # the adjusted figure under the crude one's name.
        #
        # **FINDINGS ONLY, AND IT BLOCKS NOTHING.** `answer`, `gate`,
        # `stopped_reason`, `run_status` and `completed` are all settled above
        # this line and none is touched below it. 1 fire in 234 recorded runs;
        # a veto at that rate would be a gate resting on a single observation.
        #
        # AT THE ONE RETURN, beside `bindings` and `objective`, for the reason
        # they are here: every door -- finished, uncertified, unanswerable, the
        # ceiling, a spent budget -- must file the same row, or a rate computed
        # off this field is measured over the answers that got past the gate
        # only. See `ledgers/BUILD_STATNAME.md` §4 and `BUILD_WIRESTAT.md`.
        #
        # `ref` is merged in by the CALLER rather than reached for by the
        # module, which is why `statname` imports no ledger and its tests need
        # none. It does not mutate the metas it is handed (pinned in its own
        # suite by a deep-copy comparison), so the evidence filed after this
        # line is the evidence that would have been filed without it.
        try:
            result.statistic_names = _statname.findings(
                result.answer or "",
                [{**(e.meta or {}), "ref": self.ledger.ref_for(e)}
                 for e in self.ledger.items],
            )
        except Exception:  # pragma: no cover - a finding is never worth the run
            logger.debug("could not check the answer's statistic names", exc_info=True)
        # WHICH PACKET THIS RUN RAN. Empty when no prompt was ever built, which
        # is a different fact from "the default profile" and is reported as one.
        result.prompt_profile = self.prompt_profile
        # WHICH MODEL ANSWERED, on the artifact. Beside the profile because they
        # are the same question asked of the two halves of a packet: which model,
        # and which prompt shape. An eval that varies one must record both.
        result.model_session = self._session_block()
        result.uncounted_tests = list(self.uncounted_tests)
        # A run-scoped bucket is finished with; leaving it in a process-wide
        # dict is a slow leak with no reader.
        LEDGER.reset(self.scope)

        # CONSENT, not a default. Promotion used to happen to every completed
        # run; now the run REPORTS that it could be saved and saves nothing
        # unless the user asked. See `_settle_pipeline`.
        if result.completed:
            self._settle_pipeline(result, objective)
        self._record_workspace_state(objective, result=result)
        # THE ONE RETURN, so every door -- finished, the ceiling, a spent
        # budget, a provider dropping out -- closes the durable record the
        # same way. Writes the answer node, the `runs` status and the state
        # blob; never raises.
        _run_graph.record_result(self.run_id, self.project_id, result, objective)
        # WHAT THE HARNESS MEASURED, WRITTEN UP WITHOUT THE MODEL. AFTER
        # `record_result`, because it reads the graph that call just wrote: the
        # stop reason, the obligations, the unattested files and the gate's
        # refusals are all on the output node and nowhere else.
        #
        # EVERY DOOR, not only the partial ones. A finished run's report is its
        # audit trail, and a run that answered can still have an obligation
        # worth naming. It never raises -- `build` swallows its own failures --
        # and it calls no model, which is the whole point of it.
        #
        # NOT the fourth edit W4 named: `_finish_partial` / `_partial_answer`
        # are unchanged, so `result.answer` is byte-identical with and without
        # this.
        try:
            from app.engines.partial_report import build as _build_partial

            # THE ONE DEVIATION FROM W4's VERBATIM WIRING, and it is measured.
            # W4 passes `ledger=self.ledger`; that makes `build` read the run's
            # ledger AFTER `result.evidence_count` has already recorded how big
            # it was, and `test_a_count_that_could_not_be_taken_is_not_reported_
            # as_zero` provokes its invariant by breaking the LAST read of the
            # ledger in a run -- which stopped being the count. Verified both
            # ways: with the argument that test fails, without it the same 38
            # tests pass.
            #
            # `build`'s own docstring blesses the omission: "the failure mode of
            # a missing ledger is a quieter report, never a less true one" --
            # a line carrying a figure is withheld from the PROSE and stays in
            # the structured payload, which is what items 7 and 14 read. The
            # API's own calls to `build` have no live ledger either, so this is
            # the mainstream path, not a special case.
            # THE ARGUMENT THAT WAS NEVER PASSED. `build` declares
            # `conclusions: Sequence[Conclusion] = ()` and its docstring says
            # what they add -- "the adjudicated verdicts, which the graph does
            # not hold" -- and every call in this repository took the default.
            # These are the objects built 68 lines above from `self.tests_run`,
            # handed on rather than remade.
            self._emit_phase("report")
            result.partial = _build_partial(self.project_id, self.run_id,
                                            conclusions=conclusions).to_dict()
        except Exception:  # pragma: no cover - a report must never fail a run
            logger.debug("could not build the partial report", exc_info=True)
        return result

    # ------------------------------------------------------------------
    # The workspace as files
    # ------------------------------------------------------------------
    def _record_workspace_state(
        self, objective: str, *, result: Optional[LoopResult] = None
    ) -> None:
        """Write what this run knows as `.labrynn` files beside the data.

        A workspace was a label on a row. Everything the run established lived
        in SQLite and in memory, and the user saw a chat transcript — which is
        the wrong shape for a product whose claim is that its conclusions can
        be checked. State a reader cannot see is state they have to take on
        trust.

        Called TWICE: once before the loop, so a workspace has an intent and a
        direction the moment it exists rather than only if it finishes; once
        after, with what was found. Every write is `write_quietly` — these
        files record the run, they are not a step in it, and losing the
        analysis to protect the note about the analysis is the wrong trade.
        """
        from app.engines import workspace_files as wf

        pid, run = self.project_id, self.run_id

        if result is None:
            # The root of the knowledge graph: what the user was read as
            # asking. Everything else in that graph hangs off this, and `why()`
            # walks back to it — so a run with no intent node can never answer
            # "why does it say that?".
            self.graphs.observe_intent(self.understanding, basis=f"run:{run}")
            self.graphs.persist()
            wf.write_quietly(pid, "user_intent", {
                "objective": objective,
                "dataset": self.dataset_path,
                "max_steps": self.max_steps,
                # The parsed reading of the request, where one exists — what the
                # run believes it was asked, as distinct from the words used.
                # `Understanding.to_dict()` already exists; a second
                # serialiser here would be a copy that drifts from it.
                "understanding": (self.understanding.to_dict()
                                  if hasattr(self.understanding, "to_dict")
                                  else self.understanding),
            }, run_id=run)
            if self.plan_steps:
                wf.write_quietly(pid, "research_direction", {
                    "steps": self.plan_steps,
                    "hypotheses": self.pre_registration_report(),
                }, run_id=run)
            return

        profiles = getattr(self.ledger, "_profiles", None)
        if profiles:
            wf.write_quietly(pid, "dataset_profile", {"datasets": profiles},
                             run_id=run)
        if result.answer:
            self.graphs.observe_finding(
                str(result.answer)[:160], step=len(result.steps))
        self.graphs.persist(force=True)
        wf.write_quietly(pid, "findings", {
            "answer": result.answer,
            "stopped_reason": result.stopped_reason,
            "completed": result.completed,
            "gate": result.gate,
            "divergence": result.divergence,
            "pre_registration": result.pre_registration,
            "uncounted_tests": result.uncounted_tests,
        }, run_id=run)
        # The evidence is written as its own file rather than folded into
        # findings, because it is the thing a reader checks the findings
        # AGAINST. Two files, so one can be read beside the other.
        wf.write_quietly(pid, "evidence", {
            "items": [
                {"kind": getattr(e.kind, "value", str(e.kind)),
                 "ref": e.ref_id,
                 "content": (e.content or "")[:4000],
                 # THE META IS THE CHECKABLE HALF, and it was being dropped.
                 #
                 # A REPLAYED_DERIVATION carries the script that produced it,
                 # and whether the figure reproduced AND depended on the user's
                 # data. That procedure is the entire protection for this tier:
                 # replay verifies the arithmetic and never the analysis, so a
                 # reader checks the figure by reading the code that made it.
                 # Persisting the kind without it wrote down "this was verified"
                 # and threw away everything that says what was verified —
                 # measured on DABstep 1273, whose evidence file recorded three
                 # replayed derivations with `replayed: null` and no procedure.
                 #
                 # Every kind keeps its meta, not just this one: a leak flag, a
                 # derivedFrom path and an OCR confidence are the same kind of
                 # fact about an observation, and singling one out is how the
                 # next tier gets forgotten.
                 "meta": e.meta or {}}
                for e in getattr(self.ledger, "_items", [])
            ],
        }, run_id=run)

    # ------------------------------------------------------------------
    # Budget headroom, and finishing with what is already established
    # ------------------------------------------------------------------
    def _headroom(self) -> tuple[Optional[int], int]:
        """``(tokens left, tokens a finish turn needs)``.

        `None` remaining means THERE IS NO CEILING, which is not zero and must
        never be treated as one.

        The reserve is MEASURED, not guessed, and it has three parts because a
        finish turn has three costs:

          * `_last_prompt_tokens` — the prompt this loop just built, the figure
            the client itself charged the budget with;
          * `_OBSERVATION_GROWTH_TOKENS` — how much BIGGER the next prompt is
            than that one. The finish turn carries this turn's observation in
            its history, so reserving the previous prompt's size under-reserves
            on INPUT alone, every turn, by the size of the new observation;
          * the answer, which is this run's own mean output per call but NEVER
            below `_ANSWER_FLOOR_TOKENS`. This is where the constant earns its
            name: the loop's calls emit a small action JSON (~250 tokens
            measured), so after call 1 the mean is a fraction of a 1-2k-token
            answer and an unfloored mean reserved for an answer that cannot fit
            in it. The client only projects INPUT (`client.py`
            `estimated_input`), so the answer's output tokens are never refused,
            only overspent.
        """
        spent = LEDGER.totals(self.scope)
        remaining = self.budget.remaining_tokens(spent)
        answer = max(
            spent.output_tokens // spent.calls if spent.calls else 0,
            _ANSWER_FLOOR_TOKENS,
        )
        # Before call 1 there is no measured prompt, and reserving 0 for it made
        # the turn-1 reserve a third of the real one: at max_total_tokens=9,136
        # the loop saw room for two turns, took one, and then had neither the
        # room to finish nor the notice it should have sent. The cheapest prompt
        # this loop can possibly send is the unconditional tools and nothing
        # else, which is a real lower bound rather than a guess at the real one.
        # Before call 1 there is nothing measured, so the fallback must be an
        # UPPER bound. It was a lower one — `_ALWAYS_REACHABLE`, described as
        # "the cheapest prompt this loop can possibly send" — and a reserve
        # built on the cheapest possible call is short by however much the real
        # call exceeds it. Measured: the floor is 4,526 and turn 1 of an
        # ordinary run costs 6,054, so the turn-1 reserve was 1,528 short of
        # the turn it existed to protect, and nothing caught it until the
        # preamble grew and pushed the shortfall past the answer floor.
        #
        # `reachable_tools` is computable here — it reads the WORKSPACE, not
        # any prompt — so turn 1 reserves against the set this run will
        # actually send rather than against a bound in either direction.
        if self._last_prompt_tokens:
            prompt = self._last_prompt_tokens
        else:
            try:
                prompt = preamble_tokens(reachable_tools(
                    ACTION_SCHEMA["properties"]["tool"]["enum"],
                    dataset_path=self.dataset_path,
                    affordance_block="",
                ))
            except Exception:  # a reserve must never be the thing that raises
                prompt = preamble_tokens(set(ACTION_SCHEMA["properties"]["tool"]["enum"]))
        # MEASURED growth, floored at the constant — not the constant alone.
        #
        # `_OBSERVATION_GROWTH_TOKENS` assumes the prompt grows by exactly one
        # capped observation per turn. That was true when HISTORY was the only
        # block that grew. It no longer is: WHAT THIS WORKSPACE HOLDS grows as
        # the run records hypotheses, models and findings, and recall grows with
        # what there is to recall — so a turn can add an observation AND several
        # state lines, and the reserve went 181 tokens short of the call it was
        # protecting.
        #
        # Two sources of growth cannot be predicted by one constant, and adding
        # a second constant for the state block would be the same mistake twice.
        # `_prompt_growth` is what this run has actually observed between its
        # own consecutive prompts; the constant stays as the floor, because a
        # run whose first turns happened not to grow must still reserve for the
        # observation that is certainly coming.
        # `_GROWTH_MARGIN` because the growth is EXTRAPOLATED, not known. The
        # reserve is taken before the next prompt is built, so the largest
        # growth this run has seen is a lower bound on the next one, and a turn
        # that grows more than every turn before it is exactly the turn the
        # reserve has to survive. Measured at 1.0 the shortfall was 28 tokens on
        # a 7,526 reserve — small, and still the difference between a finish
        # turn that fits and a run that stops mid-sentence. Over-reserving costs
        # unused budget; under-reserving costs the answer.
        growth = max(int(self._prompt_growth * _GROWTH_MARGIN), _OBSERVATION_GROWTH_TOKENS)
        return remaining, prompt + growth + answer

    def _measured_step_cost(self, steps_taken: int, floor: int) -> int:
        """What a STEP of THIS run has cost, in tokens, measured.

        THE RUN'S OWN ARITHMETIC, NOT A CONSTANT, and that is the whole reason
        this is a method rather than a multiplier at the call site. A number
        chosen here would be a number fitted to whatever task was last
        measured: `MEASURED_CALLS_PER_STEP` is 3.2 on an alpha corpus and the
        FIELD_10 limit task moved `remaining` by more than 39,000 tokens in one
        step, so a run whose steps are expensive and a run whose steps are
        cheap need different windows and neither is a property of the harness.
        Total spend divided by steps taken is a fact about this run.

        FLOORED, and the floor is the caller's reserve: before step 1 there is
        nothing to divide, and a window narrower than the one this replaces
        would make the change a regression in the direction that costs the
        answer. So this can widen the notice window and never narrow it.
        """
        if steps_taken <= 0:
            return floor
        spent = LEDGER.totals(self.scope)
        return max(floor, int(spent.total_tokens // steps_taken))

    def _last_step_notice(self, remaining: int, reserve: int) -> str:
        """Tell the model, in its observation stream, that this is the last one.

        The whole point of the reserve is that this arrives as an instruction
        the model can act on rather than as a run that stops mid-sentence. It
        names what to do (house rule 6) and it is explicit that a partial
        answer is a correct answer here.
        """
        return (
            "[budget] THIS IS YOUR LAST STEP. About "
            f"{remaining} tokens remain and a finish turn costs about {reserve}, so there "
            "is room for one more action and it must be finish(answer).\n"
            + _LAST_STEP_INSTRUCTION
        )

    def _final_step_notice(self, step: int, cap: int) -> str:
        """The same notice, for the ceiling that counts STEPS instead of tokens.

        THE ARITHMETIC IS THE WHOLE MESSAGE. Both numbers are the loop's own
        counters — the step about to be taken and the ceiling currently in force
        — so this says nothing that depends on the task, the files, the question
        or the model. That is deliberate: a conclusion trigger that read the
        shape of the objective would be a rule fitted to whatever objective was
        last benchmarked, and it would stop applying the moment a user phrased
        the same request differently.

        WHY IT IS A FACT AND NOT ADVICE. The harness has always known this
        number and never said it. `grep "steps remaining|steps left|max_steps"`
        over `prompt_compiler.py` returns nothing, and in this file "steps left"
        appears only inside the rare moonshot/deadlock branch — so a run's step
        budget reached the model on no turn of any run. Telling it is the
        harness disclosing its own clock, which is the opposite of telling the
        model to try harder: the thing that changes is what the model KNOWS,
        not how hard it is being asked to work.
        """
        return (
            f"[budget] THIS IS YOUR LAST STEP. This is step {step} of the {cap} "
            "this run has, so there is room for one more action and it must be "
            "finish(answer). Nothing after this one will run.\n"
            + _LAST_STEP_INSTRUCTION
        )

    def _raise_funding(self) -> None:
        """Fund the steps the run was just promised.

        Only ever upward, and only when the token ceiling was DERIVED from
        `max_steps` in the first place. An explicit `max_tokens` is somebody
        capping spend deliberately, and an engine that raises it has overruled a
        decision it was not asked about — so that budget keeps its number and
        the run stops where the operator said it would.
        """
        import dataclasses

        tokens = self.budget.max_total_tokens
        if self._tokens_were_derived:
            tokens = max(tokens or 0, budget_for_steps(self.max_steps))
        calls = max(
            self.budget.max_calls or 0,
            math.ceil(self.max_steps * MEASURED_CALLS_PER_STEP) + FINISH_CALLS,
        )
        self.budget = dataclasses.replace(
            self.budget, max_total_tokens=tokens, max_calls=calls)

    def _workspace_snapshot(self) -> Optional[dict[str, int]]:
        """Every file under the project, with its modification time.

        Cheap by construction: a project workspace holds tens of files.

        NEVER RAISES, and None IS NOT `{}`. A provenance check that kills runs is
        worse than the hole it closes, so an unreadable workspace comes back as
        None -- "could not look" -- while `{}` means it looked and the workspace
        is empty, which is a real and different answer.

        Both used to be `{}`, and `_note_model_writes` read `{}` as "mark
        nothing". So any exception here silently switched provenance off for that
        step and reported it as "the step wrote no files": the fail-open was
        indistinguishable from a clean result, which is the hole, not a guard
        against it. The partial-read path returned a HALF snapshot for the same
        reason, and a half baseline marks every file it missed as model-written.
        """
        try:
            from app.engines import workspace_tools as wt

            root = wt.resolve_in_project(self.project_id, ".")
        except Exception:  # pragma: no cover - no workspace yet
            return None
        out: dict[str, int] = {}
        try:
            for p in root.rglob("*"):
                if p.is_file():
                    try:
                        out[str(p.resolve())] = p.stat().st_mtime_ns
                    except OSError:
                        continue
        except Exception:  # pragma: no cover - a workspace being written to
            return None
        return out

    def _note_model_writes(
        self, before: Optional[dict[str, int]]
    ) -> tuple[list[str], _Check]:
        """THE BACKSTOP half of authorship: what changed on disk during a step.

        Returns (paths, check).

        NOT THE AUTHORITATIVE HALF. `_record_authorship` is: a tool that writes
        a file reports the path it wrote, and a report beats an inference. This
        exists because a sandbox script writes wherever its cwd reaches and
        reports only its stdout, so some files are named by nobody. A diff
        cannot tell WHY a file appeared -- only that it did -- which is why
        `acquired` has to be consulted below: a file a subagent FETCHED appears
        in this diff looking exactly like one it invented.

        THE CHECK IS THE POINT OF THE SECOND RETURN VALUE. `before is None`
        means the baseline could not be taken; an empty list then means
        "unknown", not "nothing was written", and a caller that cannot tell
        those apart has provenance silently disabled for that step. `Check`
        already carries that distinction and refuses to be collapsed into a
        boolean -- see `flow_inspector.Check.verdict`.
        """
        after = self._workspace_snapshot()
        if before is None or after is None:
            return [], _Check(
                False, False,
                "the workspace could not be read before or after this step, so "
                "any file it wrote is UNATTRIBUTED. Unknown provenance, not clean.",
            )
        written: list[str] = []
        for path, mtime in after.items():
            if before.get(path) != mtime:
                # ACQUIRED, NOT AUTHORED. `fetch_source` and `read_document` say
                # which file they brought in; without that, watching `delegate`
                # would mark every file a subagent legitimately went and got as
                # the model's own and then refuse to ground the data.
                if path in self._acquired:
                    continue
                self._model_written.add(path)
                written.append(path)
        return written, _Check(True, True, "")

    def _record_authorship(
        self, tool: str, action: dict[str, Any], reported: list[str]
    ) -> None:
        """THE AUTHORITATIVE half: record what the tool SAID about its own files.

        `Step.produced` is already "REPORTED, not guessed -- the capability
        already returns the path it wrote". This writes the same reports into
        the provenance record instead of leaving a filesystem diff to guess at
        them. It runs inside EVERY tool call, a subagent's included, so it knows
        which tool made which file -- where the mtime diff runs once around a
        whole `delegate` step and can only see that files appeared.

        WHICH HALF OWNS WHAT, because the split is the whole design:

          * RECORDED HERE, authoritative. `write_file` names the path it writes
            in its own arguments. `fetch_source` and `read_document` return the
            path they brought in. Those are declarations by the side that did it.
          * LEFT TO THE MTIME BACKSTOP. `run_python` reports only its stdout --
            the sandbox runs with cwd at the workspace root and a script can
            write anywhere, so nobody names those paths and a diff is the only
            thing that can find them. That is what `_note_model_writes` is for
            and why it stays.

        Both halves write `model_written`; only this one can write `acquired`,
        because only a declaration distinguishes a file FETCHED from one
        invented. A diff sees the same new bytes either way.
        """
        declared = list(reported)
        if tool == "write_file" and action.get("path"):
            declared.append(str(action["path"]))
        for path in declared:
            try:
                from app.engines import workspace_tools as wt

                resolved = str(
                    wt.resolve_in_project(self.project_id, str(path)).resolve())
            except Exception:
                continue
            if tool in _MODEL_AUTHORING_TOOLS:
                self._model_written.add(resolved)
            elif tool in _ACQUIRING_TOOLS:
                self._acquired.add(resolved)

    def _authored_by_the_model(self, path: Any) -> bool:
        """Is this path a file the run wrote for itself?

        Resolved before comparing, because "data/x.csv" and an absolute path to
        the same file are the same file, and a provenance check defeated by
        spelling is not a provenance check.
        """
        if not path:
            return False
        try:
            from app.engines import workspace_tools as wt

            resolved = str(wt.resolve_in_project(self.project_id, str(path)).resolve())
        except Exception:
            try:
                resolved = str(Path(str(path)).resolve())
            except Exception:  # pragma: no cover - an unresolvable string
                return False
        return resolved in self._model_written

    @staticmethod
    def _source_of(action: dict[str, Any]) -> Any:
        """The file a tool was pointed at. One reading, used by both callers.

        EVERY SOURCE, not the first one. `join` names its right-hand file in
        `ops[i]["right"]` -- a shipped argument with a `_need` on it in
        `DataEngine.join`, not a hypothetical -- and reading only `path` let a
        fabricated CSV be JOINED INTO the user's own file: the action named
        `data/real.csv`, the gate admitted it, and the aggregate over the joined
        frame banked a ranking with no provenance on any row. Measured: ok=True,
        `has_grounding` True, "Merchant B has the highest invented fee" came
        back GROUNDED off a file the model invented one step earlier.

        A tool that names its input something this does not read is invisible to
        the provenance check, so the rule is to read the keys that EXIST rather
        than guess at ones that might. `right` exists.
        """
        primary = action.get("path") or action.get("dataset_path")
        out: list[Any] = [action.get("path"), action.get("dataset_path")]
        ops = action.get("ops") or action.get("operations") or []
        if isinstance(ops, (list, tuple)):
            # RESOLVED THE WAY THE OP RESOLVES IT. `DataEngine.join` reads
            # `right` relative to the DATASET's directory, not the project root
            # -- so a join naming "made_up.csv" beside "data/real.csv" means
            # "data/made_up.csv". Reading it as a project-relative path finds
            # nothing, the provenance check sees an unknown file, and the
            # fabricated side of the join is admitted.
            base = pathlib.PurePosixPath(str(primary or "")).parent
            for op in ops:
                if isinstance(op, dict) and op.get("right"):
                    right = str(op["right"])
                    out.append(str(base / right) if str(base) not in (".", "") else right)
        return [x for x in out if x]

    def _named_source(self, action: dict[str, Any]) -> str:
        """What to CALL this action's input in a message to the model.

        `_source_of` returns every source an action names, because the gate has
        to judge all of them. A sentence needs one name, and joining them is how
        a refusal stays true when a join brought in a second file.
        """
        return ", ".join(str(s) for s in self._source_of(action)) or "the file"

    def _provenance(self, action: dict[str, Any]) -> tuple[bool, Optional[Any]]:
        """MAY ANYTHING MEASURED DURING THIS STEP ENTER THE LEDGER? One answer.

        Returns (admit, replay verdict or None). The verdict comes back because
        the caller that admits the observation records the procedure alongside
        it, and the caller that refuses quotes the reason.

        THE DEFECT THIS EXISTS FOR. The taint decision and the laundering
        refusal live in `run`, AFTER `_execute` has returned — and `_execute`
        writes the ledger itself, so a step could be refused as a laundered
        read and, in the same step, bank the ranking it computed over that same
        file. `check("Merchant B has the highest invented fee")` then came back
        SUPERLATIVE / GROUNDED off a CSV the model wrote, and `has_grounding`
        carried the run past the zero-evidence floor. Two independently correct
        fixes — refuse the read, record what the tool measured — composed into a
        new laundering route.

        Asking the question in one place is the fix; asking it twice at two call
        sites is the duplication this codebase keeps paying for. Both askers are
        cheap: `Replayer.verify` caches per file and drops the cached verdict
        when a script rewrites it, so the sandbox re-run happens once per file
        per version however many times this is called.
        """
        # ANY inadmissible source refuses the step. A frame built from one real
        # file and one fabrication is a fabrication: the join carried the
        # invented rows in, and nothing downstream can tell which side a figure
        # came from.
        verdict = None
        for source in self._source_of(action):
            if not self._authored_by_the_model(source):
                continue
            verdict = self._verify_replay(source)
            # `admissible`, not `reproduced`: a script that types its numbers
            # out as literals reproduces every time and reads nothing. See
            # `replay.Verdict`.
            if not (verdict is not None and verdict.admissible):
                return False, verdict
        return True, verdict

    def _verify_replay(self, path: Any) -> Optional[Any]:
        """Ask the replayer whether this file's procedure reproduces.

        Returns None when the question cannot be asked at all — an unresolvable
        path — which the caller treats as "refuse", because an unanswerable
        provenance question is not a pass.

        The sandbox entry point is handed in rather than imported by the
        replayer, so the re-run goes through exactly the path the original
        execution used. A replay that ran the code differently would be
        evidence about a procedure nobody executed.
        """
        if not path:
            return None
        try:
            from app.engines import workspace_tools as wt

            resolved = str(wt.resolve_in_project(self.project_id, str(path)).resolve())
        except Exception:
            # ALREADY RESOLVED is the common case now. `_note_model_writes`
            # reports absolute paths, and `resolve_in_project` rejects absolute
            # input by design -- so returning None here made every
            # harness-initiated verification unanswerable, which reads as
            # "refuse" and silently disabled the whole automatic path.
            try:
                candidate = pathlib.Path(str(path)).resolve()
                root = wt.resolve_in_project(self.project_id, ".").resolve()
                candidate.relative_to(root)
                resolved = str(candidate)
            except Exception:
                return None

        def invoke(code: str, project_id: str) -> dict[str, Any]:
            return self.registry.invoke(
                "sandbox_execute_python", code=code, project_id=project_id)

        try:
            return self._replayer.verify(resolved, invoke)
        except Exception:  # pragma: no cover - a replay must never kill a run
            logger.debug("replay failed", exc_info=True)
            return None

    def _may_record(self, path: Any) -> bool:
        """May anything READ OUT of this file be written down as observed?

        One question, one owner. The loop asks it to decide the evidence ledger;
        `_execute` asks it before writing the dependency graph, the knowledge
        graph and the column universe. Those writes happen INSIDE the tool, so
        they land before the loop's refusal is reached — measured: a refused
        file's invented columns entered the persistent dependency graph as
        nodes, and its profile entered the ledger's entity universe, on a step
        the harness had already declined to ground.

        A model-authored file may still qualify: if the procedure that produced
        it reproduces AND its result depends on the user's data, it is evidence
        at the replayed tier and its columns are as real as any other. Only an
        unverified fabrication is refused here.
        """
        if not self._authored_by_the_model(path):
            return True
        verdict = self._verify_replay(path)
        return bool(verdict is not None and getattr(verdict, "admissible", False))

    def _laundering_refusal(self, tool: str, path: Any) -> str:
        """Why this read is not evidence, and what would be.

        A refusal that does not name the honest route is just an obstacle. Until
        this round there was no honest route for a single computed number —
        `aggregate` demanded a grouping column — so this message would have been
        a dead end. It is not one now, and it says so explicitly.
        """
        return (
            f"NOT GROUNDED: '{path}' was written by this run, so reading it back with "
            f"{tool} measures what your own script decided, not what the data says. "
            "The rows and figures above are fine for your own reasoning and CANNOT "
            "support a figure in your final answer.\n"
            # The route READ from `_CLAIM_ROUTES`, which is where the product's
            # one answer to "how do I make a computed number citable" lives. It
            # was typed out here as well, and a third copy of a route is a third
            # thing to update when `transform_data` grows an argument.
            "TO GROUND THIS: " + _CLAIM_ROUTES[ClaimKind.NUMERIC]
        )

    def _settle_at_ceiling(self, result: LoopResult, ceiling: int) -> None:
        """The step ceiling, settled like every other door.

        This door said "The work so far stands; the conclusion does not" and
        then filed `run_status=failed`, `answer=None`, zero findings — the alpha
        defect at the one exit `_finish_partial` was never wired to, and the
        reason `max_steps_partial` existed in STOP_REASONS with no producer.

        Nothing measured still reports plain `max_steps`: `_finish_partial`
        returns False and absence stays a real value.

        `ceiling` is passed rather than read off `self.max_steps` because there
        are now two of them — the movable one the budget engine adjusts, and the
        hard one that bounds the loop regardless — and a write-up that named the
        wrong number would send the reader to raise a limit that was not the
        constraint.
        """
        detail = (f"the step ceiling of {ceiling} was reached before the agent "
                  "wrote a conclusion")
        # WHY THAT NUMBER. A ceiling that moved and then reported itself as a
        # bare figure is the misleading half of a movable budget: a run cut from
        # 25 to 13 would say "the step ceiling of 13 was reached", sending the
        # reader to raise a limit that was never the constraint — it stopped
        # because it was circling, and the cut is the finding. The last note is
        # the operative one; the earlier ones are superseded by it.
        notes = self._budget_notes
        if notes:
            detail = f"{detail}. {notes[-1]}"
        if not self._finish_partial(result, detail, "max_steps"):
            # NOTHING WAS MEASURED, so there is no partial result to write and
            # this run stays a plain failure — `answer` None, status failed,
            # zero findings. It still owes an account of itself.
            result.stopped_detail = self._empty_handed(detail, result.steps)

    def _empty_handed(self, detail: str, steps: list[Step]) -> str:
        """Why a run with nothing to show has nothing to show.

        Written into `stopped_detail`, which reaches the user through
        `stopped_explanation` and the API's `usage["note"]` — deliberately NOT
        through `answer`, because an answer is a result and this run has none.

        Everything stated here is READ from what the run did. The tools are the
        tools it called; "grounded nothing" is the ledger's own count; the
        untried paths are moonshot's, recorded when it declined to reframe the
        deadlock. Nothing is inferred about why the model worked the way it did,
        because the harness does not know that and guessing would be the same
        defect this file keeps finding in its own output.
        """
        parts = [detail]
        used = sorted({s.tool for s in steps if s.ok})
        if used:
            parts.append(
                f"It ran {len(steps)} step(s) using {', '.join(used)} and grounded "
                "nothing: no measurement the harness could re-derive, so there is no "
                "result to report rather than a result it is unsure of.")
        unwalked = self._unwalked_paths
        if unwalked:
            parts.append(
                "Approaches that were available and never walked: "
                + "; ".join(str(p) for p in unwalked) + ".")
        parts.append(
            "To get an answer here, the run needs either a measurement it can make "
            "with a grounded tool (" + grounding_tool_list() + ") or "
            "a result block naming the feature and target so the harness can re-derive "
            "the figure from the file itself. If neither is possible with the data "
            "attached, the question cannot be answered from it.")
        return " ".join(parts)

    def _finish_partial(self, result: LoopResult, detail: str, exit_reason: str) -> bool:
        """End the run with the work it has. Returns False if it has none.

        `exit_reason` is REQUIRED and has no default: a default here is how the
        budget door's name got stamped on every other door's failure.

        The alpha run measured a Simpson's-paradox reversal correctly and then
        filed `runStatus=failed`, `answer=None`, zero findings, because the
        budget ran out before the model wrote a conclusion. The analysis was
        right and the deliverable was thrown away.

        There is no budget left to ask the model for a summary, and asking
        would be the wrong thing anyway: what is written here is the HARNESS
        speaking, so it quotes the measuring steps rather than paraphrasing
        them. `stopped_reason` says exactly that, and `run_status` reports
        'partial' — not 'complete', because nothing answered the objective, and
        not 'failed', because something was established.

        The reported reason NAMES THE DOOR (`schema_failure_partial`,
        `budget_partial`, …) rather than blaming the budget for all of them:
        "the model kept returning malformed output" and "you ran out of tokens"
        need completely different things from the user, and the second sends
        them to raise a ceiling that was never the constraint.
        """
        answer = self._partial_answer(result.steps, exit_reason)
        if not answer:
            return False
        result.answer = answer
        self._emit_phase("gate")
        result.gate = AntiHallucinationEngine.check(answer, self.ledger).to_dict()
        result.stopped_reason = partial_reason(exit_reason)
        result.stopped_detail = detail
        return True

    def _partial_answer(self, steps: list[Step], exit_reason: str) -> Optional[str]:
        """What this run established, written up without a model.

        `exit_reason` is REQUIRED here too, not only on `_finish_partial`. It
        defaulted to "unknown", which has no STOP_REASONS entry, so that path
        rendered the write-up's first line — the line cross-run memory carries
        as the title — as "the run stopped at unknown first" and its remedy as
        "for a reason it did not record." Only tests ever took the default,
        which is exactly how the budget door's default survived the last round.

        Only steps in `_GROUNDING_TOOLS` are quoted, and `run_python` is
        excluded even where its result block was admitted: its observation is
        stdout from a script the model wrote, and generated material is never
        shown.

        This write-up still goes through the answer gate, and it is quoted in
        the form that survives it. Two things are needed for that, and neither
        is automatic: the truncation is on whole LINES (half of `-5.804` is
        `-5.8`, a figure the ledger does not contain), and the quote delimiters
        are stripped (`_undelimited` — a JSON key is a quoted identifier and the
        gate reads one as a column claim).

        The first line is written to be a TITLE. `workflows._finding_title`
        takes the answer's first non-markup line, and that title is what
        cross-run memory carries and the planner reads back as `prior_findings`
        — so a fixed boilerplate sentence here would make every budget-partial
        run in the store remember itself as the same run.
        """
        # REVERTED, deliberately, and the reason is worth keeping.
        #
        # Three DABstep runs spent 25 steps each in `run_python` and returned
        # `answer=None`, so I made this write up what had RUN when nothing had
        # been measured. `test_a_ceiling_that_measured_nothing_is_still_a_plain
        # _failure` refused it, and it was right: a run that grounded nothing
        # has measured nothing — `run_python` output is the model's own
        # assertion, which is the whole reason that tool is not a grounding
        # tool — and dressing it as a partial result makes every dead run look
        # like it produced something.
        #
        # The DABstep runs were not being robbed of a result. They did not have
        # one. The answer there is to use grounded tools or to take more steps,
        # not to lower what "result" means.
        # AND THE TOOL NAME IS NOT ENOUGH ON ITS OWN.
        #
        # A grounding tool pointed at a file the model's own script wrote is
        # REFUSED — the refusal goes to `history` and deliberately never to
        # `step.observation`, so the step arrives here `ok`, with its tool in
        # `_GROUNDING_TOOLS`, carrying an observation nothing marks. This quoted
        # it to the user under "Everything below was MEASURED by the harness".
        #
        # That was survivable while a transform_data observation held only row
        # counts, paths and op names — true of any file whoever wrote it. It now
        # leads with the file's literal CELL VALUES, so the same gap prints
        # invented figures to the user as harness measurements. The taint is
        # known at the moment of refusal and nowhere afterwards, which is why
        # the loop keeps it.
        #
        # `run_python` stays excluded even when its result block WAS
        # independently re-derived and admitted: what would be quoted is still
        # the script's own stdout, and generated source never leaves. That is
        # `test_the_partial_answer_never_quotes_a_script_the_model_wrote`, and
        # it is the reason this selects on `_GROUNDING_TOOLS` rather than on
        # `grounding_kind`, which is true for that step.
        measured = [s for s in steps
                    if s.ok and s.tool in _GROUNDING_TOOLS
                    and s.index not in self._refused_grounding]
        if not measured:
            return None

        tools = ", ".join(sorted({s.tool for s in measured}))
        parts = [
            # User-facing shape, not a harness document. Keep the stop door
            # factual, but lead with what the user can do with this run.
            f"This run measured {len(measured)} step(s) with {tools}, but stopped "
            f"before writing a final conclusion.",
            "",
        ]
        # GATED ON WHAT WAS ASKED, which it was not when it landed. The
        # composer writes a line beginning "Answer:" naming a leader and a
        # margin, and it fired whenever ANY two-column numeric aggregate sat
        # among the measured steps -- regardless of the question. A run asked
        # "is there a trend over time?" that stopped at the partial door would
        # be handed "Answer: <group> leads with <n>": a harness-authored WRONG
        # answer wearing the one word a reader trusts most.
        #
        # Its sibling `_missing_lead_margin` already had the right shape, so
        # the recogniser is now shared rather than duplicated -- see
        # `_contract_asks_for_a_lead`.
        composed = (self._measured_lead_summary(measured)
                    if self._contract_asks_for_a_lead() else "")
        if composed:
            parts += [composed, ""]
        parts += ["Evidence checked so far:"]
        for s in measured[-_PARTIAL_STEPS_KEPT:]:
            parts.append(f"- Step {s.index} ({s.tool})")
            parts.append(_whole_lines(_undelimited(s.observation), _PARTIAL_STEP_CHARS))
            parts.append("")
        if len(measured) > _PARTIAL_STEPS_KEPT:
            parts.append(
                f"{len(measured) - _PARTIAL_STEPS_KEPT} earlier measured step(s) are "
                "kept in the run log and are not repeated here."
            )
            parts.append("")

        verdicts = [
            f"  • {str(v['verdict']).replace('_', ' ').upper()}: {e.get('hypothesis')}"
            for e in self.pre_registration_report()
            for v in [e.get("verdict") or {}]
            if v.get("verdict")
        ]
        if verdicts:
            parts += ["Caveat:", "Some hypotheses were adjudicated before the run stopped.",
                      *verdicts, ""]

        open_claims = [
            f"  • {r.get('hypothesis')}"
            for r in self.registered.values() if not r.get("tested")
        ]
        parts.append("Caveat:")
        # An empty list and an unmeasured one are different facts, and this is
        # the empty one: every registered hypothesis was tested.
        parts += open_claims or [
            "  • No pre-registered hypothesis was left untested."
        ]
        parts.append(
            # The remedy is READ from the stop reason's own entry rather than
            # written again here: a run that died on malformed model output was
            # told to re-run with a higher maxTokens, which fixes nothing it
            # had. For the budget door this still resolves to the same sentence
            # (`STOP_REASONS['budget_partial']` carries `_RERUN_HIGHER_BUDGET`).
            "Next step: continue from the recorded evidence; no final conclusion was drawn. "
            + (STOP_REASONS.get(partial_reason(exit_reason))
               or "The run stopped before one was written, for a reason it did not record.")
        )
        # WHAT WOULD HAVE BEEN NEEDED. Only present when the run hit a deadlock
        # and `moonshot` declined to reframe it — which it does by naming the
        # conventional paths that exist and were never walked. "I could not
        # answer" without saying what is missing is not a result, and until now
        # that sentence was only ever said to the model.
        unwalked = self._unwalked_paths
        if unwalked:
            parts += [
                "",
                "Next routes to try:",
                *[f"  • {path}" for path in unwalked],
            ]
        return "\n".join(parts)

    @staticmethod
    def _measured_lead_summary(steps: list[Step]) -> str:
        """Compose a top-vs-runner-up margin from a measured aggregate table.

        This is deterministic harness composition, not a domain rule. Any
        grounded two-column aggregate where column 2 is numeric can answer the
        user shape "which group leads, and by how much?" after measurement.
        """
        row_re = re.compile(r"^\s{2}([^,\n]+),(-?\d+(?:\.\d+)?)\s*$")
        result_header = re.compile(r"^result\[\d+\]\{([^{}]+)\}:$")
        not_a_lead = ("count", "size", "nunique", "null", "nulls",
                      "missing", "nan")
        for step in reversed(steps):
            if step.tool != "transform_data" or not step.ok:
                continue
            args_text = json.dumps(getattr(step, "args", None) or {},
                                   default=str).lower()
            if any(word in args_text for word in not_a_lead):
                continue
            measure_name = ""
            try:
                for op in (getattr(step, "args", None) or {}).get("ops") or []:
                    if op.get("op") == "aggregate":
                        for agg in op.get("agg") or []:
                            measure_name = str(agg.get("column") or "").strip()
                            if measure_name:
                                break
                    if measure_name:
                        break
            except AttributeError:
                measure_name = ""
            rows: list[tuple[str, float]] = []
            in_result = False
            for line in str(step.observation or "").splitlines():
                header = result_header.match(line.strip())
                if header:
                    cols = [c.strip() for c in header.group(1).split(",")]
                    in_result = len(cols) == 2
                    rows = []
                    continue
                if not in_result:
                    continue
                if line and not line.startswith("  "):
                    in_result = False
                    continue
                m = row_re.match(line)
                if m:
                    rows.append((m.group(1).strip(), float(m.group(2))))
            if len(rows) < 2:
                continue
            ranked = sorted(rows, key=lambda item: item[1], reverse=True)
            leader, runner = ranked[0], ranked[1]
            margin = leader[1] - runner[1]
            return (
                f"Answer: {leader[0]} leads"
                f"{(' on ' + measure_name) if measure_name else ''} "
                f"with {leader[1]:.3f}; the next "
                f"highest is {runner[0]} at {runner[1]:.3f}, so the measured "
                f"lead is {margin:.3f}."
            )
        return ""

    # ------------------------------------------------------------------
    # Grounding, adjudication
    # ------------------------------------------------------------------
    def _ground_sandbox_result(self, observation: str, step_index: int) -> tuple[Optional[str], str]:
        """Admit a run_python number to the ledger ONLY if the harness re-derives it.

        Returns ``(grounding_kind_or_None, note_for_the_model)``.

        The model wrote the script, so the script's stdout is the model's own
        assertion. The single thing that makes a number in it evidence is an
        independent derivation: `cross_check_measurement` reloads the raw file
        and recomputes the statistic in a channel that never saw the claim. If
        the two agree, the RESULT BLOCK (not the free stdout) enters the ledger.
        If they disagree, nothing is admitted and the disagreement is reported —
        two derivations of one statistic that differ mean one of them is wrong,
        and the honest output of that is "the channels disagree", never a
        middle value.
        """
        try:
            from app.engines.investigation import InvestigationEngine
            from app.engines.verification_engine import (
                cross_check_grouped_aggregate,
                cross_check_measurement,
                cross_check_scalar_aggregate,
            )
            # DELIBERATELY the renderer's own parser. `artifacts.from_steps` is
            # what draws the chart, so grounding a step must cover exactly the
            # blocks that reader will find in it -- a second regex here could
            # certify a set of bars slightly different from the set drawn.
            from app.engines.artifacts import _blocks_in
        except Exception:  # pragma: no cover - defensive
            return None, ""

        block = InvestigationEngine.parse_result_block(observation)
        if not block:
            return None, (
                "\nGROUNDING: none. You wrote this script, so what it printed is your word, "
                "not a measurement — nothing in this output can support a figure in your "
                "final answer.\n"
                # READ from `_CLAIM_ROUTES`, not restated. This note and the
                # finish gate's refusal describe the SAME route, and the copy
                # that is typed twice is the copy that comes to name a tool the
                # other one has stopped recommending.
                + _CLAIM_ROUTES[ClaimKind.NUMERIC]
                + "\nThe tools that ground: " + grounding_tool_list() + ".\n"
            )

        # RESOLVED against the project, not handed over relative.
        #
        # `self.dataset_path` is workspace-relative ("data/school_outcomes.csv")
        # because every tool in this loop takes it that way. `audit_measurement`
        # is a plain file reader with no project in scope, so it resolved that
        # against the SERVER'S working directory and reported "Dataset file not
        # found at data\school_outcomes.csv; cannot re-derive independently."
        #
        # That is the single strongest verification channel in the product —
        # the only one that recomputes a figure without ever seeing the claim —
        # and it was unavailable for every relative path, which is all of them.
        # It failed OPEN and quietly: the run continued, the claim simply went
        # uncorroborated, and the observation said so in a line nobody reads.
        # Resolved here because this is the layer that knows the project.
        dataset_path = self._resolved_dataset_path()
        check = cross_check_measurement(block, dataset_path)
        if check.get("agrees") is True:
            self.ledger.add_test(
                block,
                ref_id=f"step-{step_index}:run_python",
                columns=[c for c in (block.get("feature"), block.get("target")) if c],
            )
            return EvidenceKind.RESULT_BLOCK.value, (
                "\nGROUNDING: admitted. " + str(check.get("reason") or "") + "\n"
            )

        scalar = cross_check_scalar_aggregate(block, dataset_path)
        if scalar.get("agrees") is True:
            self.ledger.add_test(
                block,
                ref_id=f"step-{step_index}:run_python",
                columns=[c for c in (block.get("of"), block.get("within_by")) if c],
            )
            return EvidenceKind.RESULT_BLOCK.value, (
                "\nGROUNDING: admitted. " + str(scalar.get("reason") or "") + "\n"
            )

        # A CHART is not a pair of columns, so the channel above returns early
        # for one: its blocks carry `measure`/`by`/`group`, one per bar. That
        # made every chart ungroundable, and once the provenance gate closed
        # `artifacts.from_steps` to steps with no grounding, ungroundable meant
        # UNRENDERABLE -- a chart of perfectly real measured data could no
        # longer be drawn. The answer is not a looser gate but the second
        # derivation channel these blocks never had: same file, same group-by,
        # same aggregate, compared bar by bar.
        #
        # Over ALL the step's blocks, not the first. Grounding is recorded per
        # step and this reader's verdict admits the whole step, so checking one
        # bar would let the other eleven ride in unchecked.
        chart_blocks = _blocks_in(observation)
        chart = cross_check_grouped_aggregate(chart_blocks, dataset_path)
        if chart.get("agrees") is True:
            for bar in chart_blocks:
                self.ledger.add_test(
                    bar,
                    ref_id=f"step-{step_index}:run_python",
                    columns=[c for c in (bar.get("by"), bar.get("of")) if c],
                )
            return EvidenceKind.RESULT_BLOCK.value, (
                "\nGROUNDING: admitted. " + str(chart.get("reason") or "") + "\n"
            )

        # Whichever channel actually had something to say. A step carrying bars
        # was refused BY THE CHART CHANNEL, and handing it the pairwise "names
        # no feature and target" would send it to fix a block it never wrote.
        reason = (chart if chart.get("bars") else (scalar if scalar.get("available") else check)).get("reason")
        return None, (
            "\nGROUNDING: REFUSED. " + str(
                reason or "the harness could not independently re-derive this statistic"
            )
            + " Nothing from this step entered the evidence ledger.\n"
        )

    def _walk_forward_for(self, result: dict[str, Any]) -> Optional[dict[str, Any]]:
        """The out-of-sample record for the target this test was run on, if any.

        Matched on target, not taken as run-global: a walk-forward run over
        `revenue` says nothing about a hypothesis regarding `churn`, and letting
        it downgrade one would be a verdict resting on the wrong evidence.
        """
        target = str(result.get("target") or "").strip()
        return self._walk_forward.get(target) if target else None

    @staticmethod
    def _with_room_for(observation: str, note: str) -> str:
        """Append `note` to `observation` so that the NOTE is what survives.

        `history` keeps `observation[:MAX_OBSERVATION_CHARS]`, so appending and
        hoping puts the note in the part that gets cut — and the observations
        that trigger a deadlock are the longest kind, a script's whole stdout.
        The note would reach the model precisely when it was least needed.

        The observation is trimmed to what is left after the note, on whole
        lines where possible, and the note is never itself truncated: a half
        sentence of advice is worse than none.
        """
        marker = "\n[…observation trimmed to make room for the note below…]"
        # THE MARKER COUNTS. Reserving room for the note and then appending a
        # marker after the trim puts the total back over the cap, which is the
        # same off-by-a-suffix this is meant to prevent.
        room = max(0, MAX_OBSERVATION_CHARS - len(note) - len(marker) - 2)
        if len(observation) <= room:
            return f"{observation}\n\n{note}"
        head = observation[:room]
        cut = head.rfind("\n")
        if cut > room // 2:
            head = head[:cut]
        return f"{head}{marker}\n\n{note}"

    def _deadlock_note(self, objective: str, decision: Any) -> str:
        """What to say when the budget gives up: a way out, or what is missing.

        `moonshot` is the engine that only speaks when every conventional path
        is closed, and its gate is cumulative — it stays silent while any
        pre-registered step is unrun or any recorded hypothesis untested. That
        silence is the useful half here: it comes back with `instead`, the list
        of paths that exist and were never walked, which is exactly what a user
        needs in order to know why this run cannot answer them.

        Never raises. This runs at the worst moment a run has; a failure to
        compose advice must not also take the write-up.
        """
        # THE HEADER IS THE TRUE ONE. "OUT OF ROAD" on a run that still has
        # twenty steps is a false statement in the one message meant to make it
        # change course, and a run told it is out of budget when it is not will
        # reasonably rush to a conclusion it has not got.
        header = ("OUT OF ROAD" if getattr(decision, "changed", False)
                  else "NOTHING TO SHOW YET")
        lines = [f"{header} — " + str(getattr(decision, "reason", ""))]
        try:
            from app.engines import moonshot as _moonshot

            shot = _moonshot.consider(self.project_id, objective=objective)
        except Exception:  # pragma: no cover - provider or store unavailable
            logger.debug("moonshot unavailable at deadlock", exc_info=True)
            return "\n".join(lines + [
                "Write up what was established and say plainly what could not be "
                "answered and why."])

        if getattr(shot, "engaged", False):
            # ONTO THE QUEUE, not just into this sentence.
            #
            # `carry_forward` is what makes this engine "part of the machine
            # rather than a decoration on the end of it": a carried proposal is
            # an untested hypothesis that gets planned, tested, adjudicated and
            # gated like any other claim, and if it is nonsense the harness says
            # so with a measurement. The orchestrator called it; this path never
            # did, so every proposal the agent loop ever generated was shown to
            # the model as prose and discarded.
            #
            # It also restores the SELF-REGULATION the module's docstring
            # describes and this path did not have: `survey` counts every
            # untested hypothesis as a road not taken, so carrying a proposal
            # vetoes the engine from speaking again until that proposal has been
            # walked to its end. Without the call, nothing stopped a run
            # generating fresh moonshots at every deadlock.
            try:
                _moonshot.carry_forward(
                    self.project_id, str(getattr(self, "run_id", "") or ""), shot)
            except Exception:  # pragma: no cover - the store is not worth the run
                logger.debug("could not carry moonshot proposals forward", exc_info=True)
            lines.append(
                "Every conventional path here is closed, so this is the one moment a "
                "reframe is worth more than another attempt at the same thing:")
            reframe = getattr(shot, "reframe", None)
            if reframe is not None:
                lines.append("  " + str(getattr(reframe, "statement", reframe))[:600])
            for proposal in list(getattr(shot, "proposals", []) or [])[:2]:
                lines.append("  - " + str(getattr(proposal, "idea", proposal))[:300])
            lines.append(
                "NOTHING HERE IS EVIDENCE and none of it may be reported as a finding. "
                "If one of them can be MEASURED in the steps left, measure it; "
                "otherwise say what you found and what you could not.")
            return "\n".join(lines)

        # Declined — and the refusal carries the answer the user needs.
        because = str(getattr(shot, "because", "") or "")
        instead = list(getattr(shot, "instead", []) or [])
        # KEPT FOR THE WRITE-UP. Everything below this point is addressed to the
        # model, and the model is the party that has just run out of steps to
        # act on it. If it dies at the ceiling the harness writes the partial
        # itself, and without this the user gets measurements and no statement
        # of what was missing — which is the half of the deadlock this whole
        # path exists to deliver.
        self._unwalked_paths = [str(p)[:200] for p in instead[:5]]
        if instead:
            lines.append(
                "There are conventional paths here that were never walked, so the "
                "honest next move is one of them rather than a new idea:")
            lines += [f"  - {str(path)[:200]}" for path in instead[:5]]
        elif because:
            lines.append(because[:400])
        lines.append(
            "If none of that is reachable in the steps left, FINISH: state what was "
            "established, what was not, and what would be needed to answer the rest — "
            "a named column, a wider date range, a file that was never attached. "
            "\"I could not answer\" without saying what is missing is not a result.")
        return "\n".join(lines)

    def _reading_choice_refusal(self, clashes: list[dict[str, Any]]) -> str:
        """Put BOTH numbers in front of the answer, at the moment it is made.

        The probe already said all of this, in the observation of the step that
        made the choice. On DABstep 1273 that was five steps before the finish
        and the run answered from the contested reading regardless. Here it
        arrives against the ANSWER — which is the only place a choice between
        two numbers can actually be made.
        """
        parts = [
            "REFUSED. Your answer rests on a filter choice nothing has settled.",
            "",
        ]
        for clash in clashes[:3]:
            cols = ", ".join(str(c) for c in (clash.get("columns") or [])) or "a column"
            parts += [
                f"  You EXCLUDED the rows holding no value in {cols}.",
                f"    your reading : {_obs(clash.get('mine'))[:200]}",
                f"    the other    : {_obs(clash.get('other'))[:200]}",
            ]
        parts += [
            "",
            "An empty cell can mean 'this rule is not scoped by that column' "
            "rather than 'this row fails that test'. In a rules table — a fee "
            "schedule, a tax table, an eligibility matrix — the first reading is "
            "usually the right one, and dropping those rows drops the rules that "
            "apply to EVERY case.",
            "",
            "Either reading may be correct and the harness is not choosing for "
            "you. Say which one your answer uses and why, or re-run under the "
            "other. An answer that names neither is not grounded, it is picked.",
        ]
        return "\n".join(parts)

    #: `A. NL`, `B) BE`, `C. ES` -- a label bound to a value, in the question or
    #: in the answer. Bounded so it cannot swallow a sentence: a label, a dot or
    #: bracket, and one short token.
    _LABELLED_OPTION = re.compile(
        r"(?<![A-Za-z0-9])([A-Z])[.)]\s*([A-Za-z0-9][\w/+-]{0,28})")

    def _mislabelled_option(self, answer: str) -> str:
        """An answer that cites a lettered option must cite the right letter.

        MEASURED, DABstep 49. The question offered "A. NL, B. BE, C. ES, D. FR".
        The run measured the fraud rate per country correctly -- BE 0.1085
        against FR 0.0593, ES 0.0573, GR 0.0531 -- and answered "A. BE". Right
        country, wrong letter. It finished in TWO steps on 21,550 tokens, the
        cleanest run of the effort, and lost on a label its own question
        contradicts.

        This is the same shape as a confidence interval printed beside a p-value
        that disagrees with it: two halves of one statement that cannot both be
        true, where the harness holds everything needed to notice.

        DELIBERATELY NARROW. It fires only when the answer BINDS a label to a
        value and the question binds that same label to a different one. An
        answer naming a bare value, or a bare letter, or listing several options
        consistently -- "A. NL is lower; the answer is B. BE" -- says nothing
        this can object to. The harness does not decide which option is right;
        it only refuses a pairing the question itself rules out.
        """
        objective = str(self._objective or "")
        answer = str(answer or "")
        if not objective or not answer:
            return ""
        options = {lab: val for lab, val in self._LABELLED_OPTION.findall(objective)}
        if len(options) < 2:
            return ""
        wrong = [
            (lab, said, options[lab])
            for lab, said in self._LABELLED_OPTION.findall(answer)
            if lab in options and options[lab].lower() != said.lower()
        ]
        if not wrong:
            return ""
        lines = ["REFUSED. The answer pairs an option letter with a value the "
                 "question gives a different letter.", ""]
        for lab, said, should in wrong[:3]:
            owner = next((k for k, v in options.items()
                          if v.lower() == said.lower()), None)
            lines.append(
                f"  You wrote {lab}. {said} -- but the question says {lab} is "
                f"{should}" + (f", and {said} is {owner}." if owner else "."))
        lines += [
            "",
            "The measurement may well be right; this is about the label it was "
            "filed under. Say the option letter that belongs to the value you "
            "measured, or say the value without a letter.",
        ]
        return "\n".join(lines)

    _OBJECTIVE_HIGH_RANKING = re.compile(
        r"\b(highest|largest|greatest|most|maximum|max|top|commonest|"
        r"highest\s+number|highest\s+count)\b",
        re.I,
    )
    _OBJECTIVE_LOW_RANKING = re.compile(
        r"\b(lowest|smallest|least|minimum|min|bottom|fewest)\b",
        re.I,
    )

    @staticmethod
    def _mentions_token(text: str, token: str) -> bool:
        token = str(token or "").strip()
        if not token:
            return False
        return re.search(
            r"(?<![A-Za-z0-9_])" + re.escape(token) + r"(?![A-Za-z0-9_])",
            text or "",
            re.I,
        ) is not None

    def _answer_contradicts_objective_ranking(self, answer: str) -> str:
        """A bare entity answer to a ranking question still has to be the winner.

        The normal superlative gate reads the answer. That is correct for prose
        like "NL has the highest count", but not for "Which country has the
        highest count?" -> "IT": the ranking claim lives in the objective while
        the answer names only a candidate. The run already recorded the ranking;
        this joins the two halves without hardcoding any benchmark's labels.
        """
        objective = str(self.state.objective or self._objective or "")
        answer = str(answer or "")
        if not objective or not answer:
            return ""
        wants_high = bool(self._OBJECTIVE_HIGH_RANKING.search(objective))
        wants_low = bool(self._OBJECTIVE_LOW_RANKING.search(objective))
        if not (wants_high or wants_low):
            return ""

        rankings = [
            e for e in self.ledger.items
            if (e.meta or {}).get("ranking")
            and (e.meta or {}).get("ranked_candidates")
            and ((e.meta or {}).get("ranked_top") or (e.meta or {}).get("ranked_bottom"))
        ]
        if not rankings:
            return ""

        def objective_names_ranking(e: Any) -> bool:
            columns = [str(c) for c in ((e.meta or {}).get("columns") or [])]
            if not columns:
                return True
            plain = objective.lower().replace("_", " ")
            return any(
                c.lower() in objective.lower() or c.lower().replace("_", " ") in plain
                for c in columns
            )

        usable = [e for e in rankings if objective_names_ranking(e)]
        if not usable:
            return ""
        ranking = usable[-1]
        meta = ranking.meta or {}
        candidates = [str(c) for c in (meta.get("ranked_candidates") or [])]
        named = [c for c in candidates if self._mentions_token(answer, c)]
        if not named:
            return ""
        wanted = [
            str(c) for c in (
                meta.get("ranked_bottom") if wants_low and not wants_high
                else meta.get("ranked_top") or []
            )
        ]
        if any(n in wanted for n in named):
            return ""
        return (
            "REFUSED. The objective asks for the "
            + ("lowest" if wants_low and not wants_high else "highest")
            + " ranked candidate, and the recorded ranking puts "
            + ", ".join(wanted)
            + " there. Your answer names "
            + ", ".join(named)
            + ". Re-read the grouped aggregate and answer from the recorded "
            "top/bottom candidate, or explicitly explain a different ranking measure."
        )

    _MODEL_FAMILY_CLAIMS: tuple[tuple[re.Pattern[str], str], ...] = (
        (re.compile(r"\bmixed[-\s]?effects?\b|\brandom[-\s]?effects?\b", re.I),
         "mixed-effects/random-effects"),
        (re.compile(r"\bmultilevel\b|\bhierarchical\b", re.I),
         "multilevel/hierarchical"),
    )

    def _invented_model_family(self, steps: list[Step], answer: str) -> str:
        """Do not upgrade the method beyond what the tool actually ran.

        A logistic regression is not a mixed-effects logistic regression. That
        adjective changes the estimand and the error structure, and a user can
        rely on it. The evidence gate grounds numbers; this guards the named
        method family.
        """
        said = str(answer or "")
        if not said:
            return ""
        observed = "\n".join(str(s.observation or "") for s in (steps or []) if s.ok)
        hits = [name for pattern, name in self._MODEL_FAMILY_CLAIMS if pattern.search(said)]
        invented = [
            name for name in hits
            if not re.search(name.replace("/", "|").replace("-", "[-\\s]?"), observed, re.I)
        ]
        if not invented:
            return ""
        return (
            "REFUSED. The answer names a model family that no tool reported running: "
            + ", ".join(invented)
            + ". Report the method exactly as measured in the observations "
            "(for example, ordinary logistic regression if the tool says model=logistic), "
            "or run a tool that actually fits the named model family."
        )

    def _unresolved_reading_choice(self, answer: str) -> list[dict[str, Any]]:
        """Contested filter readings this answer never acknowledges.

        The sibling of `_unresolved_rate_choice`, and it exists for the same
        reason: a run may choose either reading, but not without seeing the
        other. Where that one guards a total against a rate, this guards a
        filter that dropped rows holding NO VALUE in the column it tested --
        which is one reading of an empty cell, and keeping them is the other.

        MEASURED, DABstep 1273. The harness re-ran the run's own op list with
        those rows kept, found 0.120132 against the run's 0.117667, and put both
        in the observation with a note saying the two differ. The run answered
        0.117667. It was handed the correct number, labelled, and did not take
        it -- so the observation is not enough and this is the finish condition.

        DELIBERATELY GENEROUS, like its sibling: quoting the other figure
        anywhere, or naming the column the choice turned on, counts as having
        seen it. The aim is to stop a SILENT choice, never to dictate which
        choice is made -- excluding unscoped rows is a legitimate reading and a
        harness that insisted otherwise would be wrong exactly as often.
        """
        if not answer:
            return []
        said = str(answer).lower()
        open_ones = []
        for clash in self._sensitivity_clashes:
            if any(str(c).lower() in said for c in (clash.get("columns") or [])):
                continue
            # THE NUMBER ITSELF COUNTS AS HAVING SEEN IT. Reuses
            # `antihallucination._numbers_in`, which is the module that owns
            # "what is a figure in this text" -- a second extractor here would
            # be two answers to one question, which is the defect class this
            # file keeps meeting.
            from app.engines.antihallucination import _numbers_in

            other = _numbers_in(_obs(clash.get("other")))
            said_numbers = _numbers_in(str(answer))
            # QUOTED TO FEWER DECIMALS IS STILL QUOTED. Set intersection refused
            # an answer saying "0.120132" because the stored reading is
            # 0.1201319444 -- the run HAD acknowledged the other number and was
            # bounced for writing it the way a person writes it. A gate that
            # fires on the correct behaviour is worse than no gate.
            if other and any(math.isclose(a, b, rel_tol=1e-4)
                             for a in said_numbers for b in other):
                continue
            open_ones.append(clash)
        return open_ones

    def _unresolved_rate_choice(self, answer: str) -> list[dict[str, Any]]:
        """Clashes this answer never acknowledges.

        A total and a rate are different questions, and when they name
        different winners the run has to pick one KNOWINGLY. The test is
        deliberately generous: mentioning the other group anywhere in the
        answer counts as having seen it. The aim is to stop a silent choice,
        not to dictate which choice is made — "which region has the most
        fraud" has a legitimate total answer, and a harness that insisted on
        rates would be wrong exactly as often.
        """
        if not answer:
            return []
        said = answer.lower()
        # NAMING THE OTHER GROUP IS NOT ENGAGING WITH THE OTHER MEASURE.
        #
        # MEASURED: the first version of this check asked only whether the
        # rate-leader appeared in the answer. The run listed all four countries
        # with fraud counts AND transaction totals, mentioned the rate-leader in
        # that table, ranked by the count, and passed — a silent choice wearing
        # a citation. The group was in view; the measure never was.
        #
        # So what is required is that the answer SAYS WHAT IT RANKED BY. It may
        # still rank by the total — "which region has the most fraud" is a real
        # question with a total answer — and an answer that states its measure
        # passes whichever one it chose. The harness is not picking the answer,
        # it is refusing to let the measure go unstated.
        states_a_measure = bool(_MEASURE_STATED_RE.search(said))
        out = []
        for clash in self._rate_clashes:
            by_total = str(clash.get("topByTotal") or "").lower()
            by_rate = str(clash.get("topByRate") or "").lower()
            if not by_total or not by_rate:
                continue
            if by_total in said and not states_a_measure:
                out.append(clash)
        return out

    def _rate_choice_refusal(self, unresolved: list[dict[str, Any]]) -> str:
        """Send it back, naming the other answer and what decides between them."""
        lines = [
            "NOT FINISHED — an ambiguity this run measured has been resolved without "
            "being stated.",
            "",
        ]
        for clash in unresolved:
            lines.append(f"  {clash.get('note')}")
        lines += [
            "",
            "Your answer names the group that leads on the TOTAL and never mentions the "
            "one that leads on the RATE. Both are defensible answers to different "
            "questions, so decide which the objective is asking for and SAY SO — name "
            "the measure you ranked by, and say what the other one gives. Taking more "
            "steps to settle this is the right trade; finishing sooner on the wrong "
            "measure is not.",
        ]
        return "\n".join(lines)

    def _adjudicate_test(self, entry: dict[str, Any], result: dict[str, Any]) -> Any:
        """Judge one pre-registered hypothesis against what actually ran."""
        hyp = entry.get("structured")
        key = str(entry.get("key") or entry.get("feature") or "hypothesis")
        if hyp is None:
            return None
        try:
            from app.engines.adjudicate import adjudicate as _adjudicate

            # A claim that held where it was fitted and lost to a naive baseline
            # out of sample is SUPPORTED_IN_SAMPLE_ONLY, not SUPPORTED. The
            # verdict, its blocking behaviour and its tests all existed; this
            # kwarg is the whole reason none of it could ever fire.
            verdict = _adjudicate(hyp, result, robustness=self._walk_forward_for(result))
        except Exception:  # pragma: no cover - a verdict must not kill a run
            logger.warning("adjudication failed for %s", key, exc_info=True)
            return None
        self.adjudications[key] = verdict
        entry["verdict"] = verdict.to_dict()
        # Into the KNOWLEDGE GRAPH, as the edge this verdict earns. The verdict
        # string is looked up rather than branched on there, so a verdict added
        # to `AdjudicationVerdict` becomes an edge the day it exists — the
        # drift this codebase has paid for five times.
        self.graphs.observe_verdict(
            str(entry.get("hypothesis") or entry.get("claim") or key),
            verdict, step=int(entry.get("first_tested_at_step") or 0))
        # Into the PROGRAM ledger, so this verdict is still answerable in six
        # months. A verdict that lives only in this run answers "what did the
        # test say"; the program answers "when did this stop being true", which
        # is the question the product exists for and the one a coding agent
        # cannot reconstruct after the fact.
        #
        # `_walk_forward_for(result)` is the same call the `robustness=` kwarg
        # makes above, so what is recorded is the evidence the verdict was
        # actually reached on, not a second opinion gathered later.
        try:
            from app.engines import program

            program.record(self.project_id, program.from_adjudication(
                verdict, run_id=self.run_id, key=key,
                out_of_sample=self._walk_forward_for(result) or {}))
        except Exception:  # pragma: no cover - a ledger write must not kill a run
            logger.warning("program ledger write failed for %s", key, exc_info=True)
        return verdict

    @staticmethod
    def _temporal_detail(ts: dict[str, Any]) -> str:
        """The temporal picture, with REFUSED presented as a RESULT.

        A previous integration of this engine printed a refusal as if the tool
        had crashed, which made the single most valuable thing it does look like
        a defect. `status == "refused"` means a number exists and would have
        been wrong; the differenced fit underneath it is the answer in most of
        those cases, so both are on the flat contract and both are printed.
        """
        eff = ts.get("effective_n") or {}
        refused = ts.get("status") == "refused"
        lines = [
            f"TEMPORAL VERDICT: {ts.get('temporal_verdict') or 'not assessed'}  "
            f"(order_by={ts.get('order_by')}, {ts.get('order_kind')})",
            f"  standard errors: {ts.get('se_kind') or 'not reported'}   "
            f"effective n: {eff.get('n_eff')} of {eff.get('n')} "
            f"(autocorrelation inflation {eff.get('inflation')})",
            "",
        ]
        if refused:
            lines += [
                "REFUSED — this is a RESULT, not a failure. A level regression between "
                "these series would have come back significant whether or not any "
                "relationship exists (measured: 88% of independent random-walk pairs). "
                "Report the refusal and the differenced fit below; do not re-run this as "
                "a plain correlation to get a number.",
                f"  reason: {ts.get('reason') or 'no reason reported'}",
            ]
        lines += [
            f"  LEVEL {ts.get('statistic_name') or 'estimate'} = {ts.get('statistic')}  "
            f"ci = {ts.get('ci')}",
            f"  p_value = {ts.get('p_value')}   n = {ts.get('n')}",
            "",
            "ON FIRST DIFFERENCES (period-to-period change, the answer when the level "
            "fit is refused):",
            f"  differenced statistic = {ts.get('differenced_statistic')}  "
            f"ci = {ts.get('differenced_ci')}",
            f"  differenced p = {ts.get('differenced_p_value')}   "
            f"n = {ts.get('differenced_n')}",
        ]
        if ts.get("caveat"):
            lines += ["", f"CAVEAT: {ts['caveat']}"]
        return "\n".join(lines)

    @staticmethod
    def _p_belongs_to(focal: dict[str, Any]) -> str:
        """Say so when the headline p is NOT the interval's p.

        A one-hot feature becomes several terms, and `_pick_focal` reports ONE
        term's estimate and confidence interval beside the JOINT test over the
        whole block. Both choices are right on their own -- reporting the
        largest term's own p instead would be multiple-comparison shopping --
        but printed side by side with nothing between them they read as one
        result, and they are answers to two different questions.

        MEASURED, BLADE `amtl`. `genus` has four levels, so three terms. The
        line printed "coefficient = 0.0377 [-0.00039, 0.0758]  p = 0.0308" and
        the run concluded "statistically significant at the 0.05 level". The
        interval covers zero; the p implied by that interval is 0.0524. The
        reversal detector had ALREADY said so in the same observation -- "every
        conditioned estimate covers the null" -- and the verdict overrode it.

        `p_value_kind` and `term_p_value` exist for exactly this and are carried
        all the way here. `fact_checker_engine`, `timeseries` and
        `verification_engine` all read them; the one place that shows the
        numbers to the model did not.
        """
        kind = str(focal.get("p_value_kind") or "wald")
        if kind == "wald":
            return ""
        own = focal.get("term_p_value")
        # The kind string usually already carries the word "test", so do not
        # add a second one -- "a joint F-test test" reads like a typo and a
        # reader who notices it trusts the rest of the line less.
        noun = kind if "test" in kind.lower() else f"{kind} test"
        said = (f"  [the p is a {noun} over ALL terms of this feature, not of "
                f"the interval beside it")
        if isinstance(own, (int, float)):
            said += f"; this term's own p is {own:.4g}"
        return said + "]"

    def _stamp_source_path(self, ref_id: str, path: str) -> None:
        """WHICH FILE the rows a test just filed came from.

        `add_test` records `measured_columns` — WHICH columns — and `n` — HOW
        MANY rows — and nothing at all about WHICH rows, so **two tests over
        two different files are indistinguishable in the evidence artifact**.
        Only `run_nodes.attrs.inputs.path` in the store has it, and the store
        is not what a checker reads. `BUILD_COHORT.md` §4, gap 1.

        NOT A KWARG ON `add_test`, WHICH IS WHERE IT BELONGS, and the reason is
        scheduling rather than design: `antihallucination.py` is held by another
        builder this round and a one-word signature change inside someone else's
        in-flight edit is the collision this project keeps paying for. Stamping
        the meta dict in place is exactly what `disclose_provenance` does to the
        same rows, one call later, so the mechanism is not new — only the
        caller. **When that file is free, this becomes
        `add_test(..., source_path=path)` and this method is deleted**; a test
        in `test_an_evidence_file_says_where_its_rows_came_from.py` pins the FACT
        and not the route, so the move costs nothing.

        THE REF IS CHECKED RATHER THAN ASSUMED. `add_test` returns early on a
        falsy result, and a blind `items[-1]` would then stamp whatever the
        PREVIOUS tool filed — attributing one step's input file to another
        step's observation, which is worse than recording nothing.

        SAFE FOR THE GROUNDING POOL, and this is measured, not asserted:
        `_measured_scalars` walks every non-underscore meta value on a
        STATISTICAL_TEST and admits anything `float()` accepts. A path is a
        string that `float()` refuses, so it enters no pool. Pinned
        DIFFERENTIALLY rather than by inspection, in
        `test_the_new_meta_keys_contribute_nothing_to_the_grounding_pools`:
        the pools are computed over the same items with and without this
        round's keys and compared, because `rowsIn` is 160 and so is the
        test's `n` and a coincidence is not an invariant.
        """
        if not path or not ref_id:
            return
        try:
            items = self.ledger.items
            if items and items[-1].ref_id == ref_id and items[-1].meta is not None:
                items[-1].meta["source_path"] = str(path)
        except Exception:  # pragma: no cover - a provenance note is never worth the run
            logger.debug("could not record the test's input path", exc_info=True)

    @staticmethod
    def _why_not_ordered(order_why: str) -> str:
        """The sentence saying why this test is cross-sectional, if there is one.

        `order_for` RETURNS this and it was assigned and never read -- the
        computed-then-discarded shape, on the one decision a reader of the
        result most needs explained. The dataset's own prompt block carries the
        verdict, but the OBSERVATION did not, so a run that chose a
        cross-sectional route showed the model a test name and no account of why
        that name and not `timeseries`.

        MEASURED, BLADE `soccer`: birthdays parse as dates, so before the axis
        had to be earned the run routed 124,621 cross-sectional dyads through a
        time-series analysis "ordered by birthday". Now that the axis is refused
        the run takes the right route -- and without this, it would take it in
        silence, which is the same decision made invisibly.
        """
        said = str(order_why or "").strip()
        return f"  ordering={said}" if said else ""

    @staticmethod
    def _multivariate_detail(mv: dict[str, Any]) -> str:
        """The crude/adjusted/stratified picture, reversal verdict FIRST.

        The reversal verdict is the reason this branch exists. On the audited
        file the crude estimate said "tickets are protective, p = 1e-34" and
        every within-tier estimate said nothing at all — the aggregate sign was
        a tier artefact. That is the deep hidden pattern the product promises,
        and burying it under a JSON dump would be the same as not computing it.
        """
        rev = mv.get("reversal") or {}
        lines = [
            f"REVERSAL: {rev.get('verdict', 'not assessed')} — "
            f"{rev.get('detail', 'no detail reported')}",
            "",
        ]
        crude = mv.get("crude") or {}
        adjusted = mv.get("adjusted") or {}
        for label, fit in (("crude", crude), ("adjusted", adjusted)):
            focal = (fit or {}).get("focal") or {}
            if not focal:
                continue
            lines.append(
                f"  {label:9s} {focal.get('effect_measure')} = {focal.get('estimate')} "
                f"[{focal.get('ci_low')}, {focal.get('ci_high')}]  p = {focal.get('p_value')}  "
                f"n = {focal.get('n')}  direction = {focal.get('direction')}"
                + AgentLoop._p_belongs_to(focal)
            )
        strat = mv.get("stratified") or {}
        for level in (strat.get("strata") or []):
            focal = (level.get("focal") or {}) if isinstance(level, dict) else {}
            lines.append(
                f"  stratum {level.get('level')!r}: "
                + (
                    f"{focal.get('effect_measure')} = {focal.get('estimate')} "
                    f"[{focal.get('ci_low')}, {focal.get('ci_high')}] p = {focal.get('p_value')} "
                    f"n = {focal.get('n')}"
                    + AgentLoop._p_belongs_to(focal)
                    if focal else str(level.get("reason") or "no estimate")
                )
            )
        return "\n".join(lines)

    def _finish_test(
        self,
        *,
        result: dict[str, Any],
        feature: str,
        target: str,
        p_value: Any,
        n_used: int,
        step_index: int,
        header: str,
        detail: str,
    ) -> tuple[str, bool, Optional[str]]:
        """Multiplicity, pre-registration ordering and ADJUDICATION for one test.

        Shared by the bivariate and multivariate branches so the two cannot
        drift: a run whose adjusted test skipped the false-discovery denominator
        would report a corrected p over half its tests.
        """
        from app.engines.verification_engine import benjamini_hochberg

        self.tests_run.append({
            "feature": feature, "target": target, "p_value": p_value,
            "source": "test_hypothesis",
            # CARRIED, because this row was the whole reason the verdict died.
            # `tests_run` kept feature/target/p_value/source, `adjudicate` reads
            # only the PRESENCE of the `reversal` key and never the verdict
            # inside it, and the finish seam had nothing to append. The block
            # was computed and then dropped on the floor one statement later.
            "robustness": result.get("robustness"),
            # THE SAME CARRY, FOR THE IDENTIFICATION VERDICT, and it is the
            # ADDITIVE half of that promotion. `multivariate.identification_note`
            # is defined once and called by nothing in `app/` -- built, tested
            # and unreachable -- and the reason the finish seam cannot reach it
            # is that the row it would read did not carry the verdict.
            #
            # THE OTHER HALF IS NOT HERE, DELIBERATELY: appending the block to
            # `result.answer` mutates a field that is gated, titled and carried
            # into cross-run memory, and that is a verdict-moving change needing
            # its own evidence round (BUILD_HANDOFF's own reason for not
            # swapping `_partial_answer` in one round). This line moves nothing
            # and makes that round a one-edit job. MEASURED for whoever takes
            # it, BUILD_ROUTER Part VI.4: the note gates clean (0 blocking of 10
            # claims) when the run's ledger holds the figures it renders, and
            # blocks on all four of them when it does not.
            "reversal": result.get("reversal"),
            "controls": list(result.get("controls") or ()),
        })
        # EVERY STRATUM IS A COMPARISON, and each one was counted as zero.
        #
        # `stratify_by` re-estimates the effect inside each level, which is the
        # standard way to look at subgroups — and a single call over six regions
        # is six chances for one of them to clear p < 0.05. The denominator saw
        # one. So the Benjamini-Hochberg line printed beside the result was
        # computed over a count that understated the tests actually performed,
        # and understating a false-discovery correction is worse than not
        # reporting one: it carries the authority of a correction while being
        # the wrong number.
        #
        # MEASURED on `survey_wave`, whose whole trap is 6 x 5 x 4 = 120
        # subgroup cells with no true effect anywhere in them — exactly the
        # shape where an uncorrected subgroup scan finds something every time.
        #
        # Recorded with their own source so the MULTIPLICITY line can say where
        # the denominator came from, and so a reader can tell a run that made
        # one comparison from a run that made thirty.
        for level in ((result.get("stratified") or {}).get("strata") or []):
            focal = (level.get("focal") or {}) if isinstance(level, dict) else {}
            if focal.get("p_value") is not None:
                self.tests_run.append({
                    "feature": feature, "target": target,
                    "p_value": focal.get("p_value"),
                    "source": "stratum",
                    "level": level.get("level"),
                })
        # Frozen on the FIRST test of this feature. Using the current step
        # instead would let a re-test move the bar a registration has to clear,
        # which is the loophole being closed.
        first_test = self.first_test_step.setdefault(feature, step_index)
        bh = benjamini_hochberg([t["p_value"] for t in self.tests_run])

        pre = self._lookup_registration(feature, target=target)
        verdict = None
        if pre:
            pre["tested"] = True
            # Decided once, from two frozen indices: a registration that did not
            # precede the first test can never become one.
            pre.setdefault("first_tested_at_step", first_test)
            pre["pre_registered"] = (
                int(pre.get("registered_at_step", 0)) < pre["first_tested_at_step"]
            )
            verdict = self._adjudicate_test(pre, result)

        body = [
            header,
            detail,
            "",
            f"MULTIPLICITY: {len(self.tests_run)} p-value(s) in the correction denominator "
            f"({sum(1 for t in self.tests_run if t.get('source') == 'test_hypothesis')} from "
            f"test_hypothesis, "
            # Named separately because a reader has to be able to tell a run
            # that made one comparison from one that made thirty inside a
            # single stratified call.
            f"{sum(1 for t in self.tests_run if t.get('source') == 'stratum')} from strata, "
            f"{sum(1 for t in self.tests_run if t.get('source') not in ('test_hypothesis', 'stratum'))} "
            "derived from rank_signals).",
            f"  Benjamini-Hochberg: {json.dumps(bh, default=str)[:600]}",
        ]
        # WHAT THIS n COULD HAVE SEEN, on every null this harness reports.
        #
        # MEASURED, alpha 06B — a question entirely about power ("Sample there
        # is small") answered with no statement of what was detectable. The
        # sentence existed: `magnitude.minimum_detectable`. It reached a report
        # only through the VERDICT line, which is appended only when a
        # hypothesis was PRE-REGISTERED, and 06B never called
        # `record_hypothesis`. A null's power is a property of its n, not of
        # whether the model registered a claim first.
        #
        # Alpha and power are read back OUT of the returned dict rather than
        # typed here, so this line can never state a threshold different from
        # the one the number was computed at.
        try:
            from app.engines import magnitude as _magnitude

            _mde = _magnitude.minimum_detectable(int(n_used or 0))
            _p = float(p_value) if p_value is not None else None
            if (_p is not None and _mde.get("value") is not None
                    and _p >= float(_mde["alpha"])):
                body.append(
                    f"POWER: no significant effect at n = {n_used}. A correlation of about "
                    f"{abs(float(_mde['value'])):.2f} or larger would have been detected at "
                    f"alpha = {float(_mde['alpha']):g} with {float(_mde['power']):.0%} power; "
                    "anything smaller this sample could not have seen. Say what WAS detectable "
                    "— a null on an n this size is a limit of the sample, not a finding about "
                    "the world."
                )
            elif _p is not None and _p >= 0.05 and _mde.get("reason"):
                # n below the Fisher transform's floor. "Nothing was detectable"
                # is a stronger statement than a missing line, not a weaker one.
                body.append(
                    f"POWER: no significant effect, and {_mde['reason']}. This sample could "
                    "not have detected an effect of any size; report that rather than the null."
                )
        except (TypeError, ValueError):
            pass
        except Exception:  # pragma: no cover - a test must still return
            logger.warning("power line unavailable", exc_info=True)

        uncounted = sum(int(u.get("detected_call_sites") or 0) for u in self.uncounted_tests)
        if uncounted:
            body.append(
                f"  UNCOUNTED: at least {uncounted} further test(s)/comparison(s) were run "
                "outside this denominator (see the NOTE on those steps). No p-value from "
                "them is machine-readable, so the false-discovery rate above is "
                "UNDERSTATED — treat the adjusted p-values as a floor on the correction owed."
            )

        if verdict is not None:
            # This REPLACES "PRE-REGISTERED: yes". That line compared two step
            # indices and announced a scientific result: it said "yes" over a
            # claim about an adjusted odds ratio answered by a Pearson r of the
            # opposite sign. The ordering is still reported — it is a real fact —
            # but it is no longer allowed to stand in for a judgement.
            body.append(
                f"VERDICT: {verdict.verdict.value.upper()} — {verdict.reason}"
                + (f"\n  mismatch: {verdict.mismatch_kind}" if verdict.mismatch_kind else "")
                + (f"\n  falsifiers that FIRED: {verdict.fired}" if verdict.fired else "")
                + (f"\n  falsifiers that could not be evaluated: {verdict.unevaluable}"
                   if verdict.unevaluable else "")
                + (
                    f"\n  PRE-REGISTERED: recorded at step {pre['registered_at_step']}, in "
                    f"advance of the first test of '{feature}' at step {first_test}."
                    if pre.get("pre_registered") else
                    f"\n  PRE-REGISTERED: NO — recorded at step {pre['registered_at_step']}, "
                    f"AFTER '{feature}' was first tested at step {first_test}. Stating a "
                    "prediction once the result is in is a story, not a prediction; the "
                    "verdict above stands, but it is exploratory, not confirmatory."
                )
                + (f"\n  (matched because {pre['matched_by']})" if pre.get("matched_by") else "")
                + "\n  claim: " + str(pre["hypothesis"])
            )
        elif pre and pre.get("pre_registered"):
            body.append(
                f"PRE-REGISTERED: recorded at step {pre['registered_at_step']}, before this "
                f"feature was first tested at step {first_test}. NO VERDICT: the falsifier "
                "carried no machine-checkable condition, so the harness can report the "
                "ordering and nothing more."
                + "\n  claim: " + str(pre["hypothesis"])
                + "\n  you said this would be falsified if: " + str(pre["falsifier"])
            )
        elif pre:
            body.append(
                f"PRE-REGISTERED: NO — the hypothesis was recorded at step "
                f"{pre['registered_at_step']}, AFTER '{feature}' was first tested at step "
                f"{first_test}. Stating a prediction once the result is in is a story, not "
                "a prediction. Report this as exploratory; the harness records it as such "
                "regardless of how you narrate it."
            )
            self._note_exploratory(
                feature, f"registered at step {pre['registered_at_step']}, after "
                         f"'{feature}' was first tested at step {first_test}")
        else:
            body.append(
                "PRE-REGISTERED: NO. This test was not declared in advance, so it is "
                "exploratory. Report it as exploratory, not as a confirmed prediction."
            )
            self._note_exploratory(feature, "no hypothesis covering it was ever recorded")
        return "\n".join(body)[:MAX_OBSERVATION_CHARS], True, None

    def blocking_adjudications(self) -> list[Any]:
        """Verdicts that forbid reporting the claim as a confirmation."""
        return [a for a in self.adjudications.values() if getattr(a, "blocks", False)]

    @staticmethod
    def _adjudication_refusal(blocking: list[Any]) -> str:
        """What a blocking verdict forbids, and — as of this change — what it does not.

        IT SAID "CANNOT BE REPORTED AS A RESULT", AND IT MEANT "AS A
        CONFIRMATION". The two were never the same sentence: a refuted
        pre-registered hypothesis IS a result, and one of the better ones a run
        can produce. Written the first way it reads as a ban on reporting, and a
        model that reads it that way has one move left.

        MEASURED, BLADE `reading`. finish 1 carried the correct null — "Reader
        View is not associated with higher reading speed … r = -0.019 (p = 0.70)
        … the data do not support the claim", with `unanswerable: false`. This
        refusal bounced it on a TEST MISMATCH verdict. finish 2 was "I could not
        determine whether the Reader View layout improves reading speed … from
        the available data", filed `unanswerable`, and the run went out as
        `failed`. The gate took a correct reported null and converted it into an
        abstention — the exact failure it was built to prevent, produced by the
        wording of the guard rather than by the guard.

        So the text names the exit it always intended, and closes the one it
        never did. `_abstained_on_a_measurement` holds that closure from the
        other side.
        """
        lines = [
            "ADJUDICATION (the harness, not you): a pre-registered hypothesis cannot be "
            "reported as a CONFIRMATION in the state it is in.",
        ]
        for a in blocking:
            lines.append(f"  • {a.headline()} — {a.reason}")
        lines.append(
            "IT CAN STILL BE REPORTED, and should be. A refuted hypothesis is a RESULT: "
            "\"no effect\", with its statistic, its n and its p-value, is an answer to the "
            "question and is accepted as one. Say what the test found and that it does not "
            "support the claim. Or run the test that can actually evaluate the claim "
            "(test_hypothesis with the `controls` / `stratify_by` the hypothesis named). "
            "This verdict travels with the answer either way.\n"
            "ABSTAINING IS NOT ONE OF THE EXITS. Finishing with \"I could not determine\" "
            "over a test that returned a verdict is refused separately."
        )
        return "\n".join(lines)

    #: Words an answer uses when it is comparing ITS figures to A PAPER'S. Not
    #: a general claim detector -- the evidence gate already owns that. This is
    #: narrowly "did this answer just adjudicate a reproduction in prose".
    _COMPARING = (
        "claimed", "the paper reports", "paper reports", "reported in the paper",
        "exact match", "matches the paper", "reproduced", "recomputed",
        "discrepancy", "vs. paper", "against the paper",
    )

    def _window_tokens(self) -> int:
        """This model's input window, or 0 when nothing knows it.

        0 rather than a default, so `history_window` can tell "small window"
        from "unmeasured" and fall back to the fixed count only in the second
        case. Probed from the live client, which is what `detect_window`
        resolves through the capability registry and the provider's own board.
        """
        try:
            from app.engines.context_engine import detect_window

            window, _source = detect_window(self.llm)
            return int(window or 0)
        except Exception:  # pragma: no cover - budgeting must never raise
            return 0

    # ------------------------------------------------------------------
    # MODEL SESSION AND THE SWITCH
    #
    # "The model never owns continuity. Labrynn owns continuity."
    # ------------------------------------------------------------------
    def _open_session(self, reason: str):
        """Record which model this run uses; return (state, switch-or-None).

        ONE EXCEPTION IS NOT SWALLOWED, and it is deliberate. Everything else in
        this method is bookkeeping and bookkeeping must never fail a run, so it
        is caught and logged. `ContinuityError` is different: it means the switch
        could not be made durable, and a switch is the event that licenses
        throwing away the previous model's context. Continuing past it would
        destroy the old context and keep no record of why -- silently, and again
        on the next run. That is the one failure worth a traceback.
        """
        try:
            state = _model_session.for_llm(
                self.llm,
                prompt_profile=self._prompt_profile_name or "",
                profile_source=("AgentLoop(prompt_profile=...) -- the arm selected by the "
                                "caller" if self._prompt_profile_name else ""),
            )
            switch = _model_session.open_session(
                self.project_id, self.run_id, state,
                reason=reason, reachable=_ALWAYS_REACHABLE)
        except _model_session.ContinuityError:
            raise
        except Exception:  # pragma: no cover - a record must never fail a run
            logger.debug("could not open a model session", exc_info=True)
            return None, None
        return state, switch

    def switch_model(self, model: str, *, reason: str = "") -> Optional[Any]:
        """Point this run at a different model, mid-run. Records and recompiles.

        NOTHING BLOCKS AND NOTHING IS DECIDED DIFFERENTLY. The plan, the
        pre-registrations, the evidence ledger, the budget scope, the step
        counter and every gate are untouched; what changes is who answers the
        next turn, what window the next prompt is budgeted against, and that the
        turns belonging to the previous model stop being sent.

        The previous model's turns are DROPPED, not compacted. They are its own
        prose, and the next prompt is a handoff re-derived from the store --
        which is the whole claim, and is checked rather than asserted:
        `_switch_probes` carries fingerprints of the dropped turns and the first
        prompt built afterwards is scanned for them.

        A target too small to hold the preamble is REPORTED with the shortfall
        in tokens and is not refused, for `minimum_contract`'s reason: the
        provider is the authority on its own limit.
        """
        previous = self._session
        self.llm = LabrynnLLM(scope=self.scope, model=model, temperature=0.0)
        # LAYER 1 OF `detect_window`, USED AS IT IS DOCUMENTED: "a caller holding
        # a configured client is the authority on that client". Without this the
        # window would still resolve through `describe_active_model()`, which is
        # the PROCESS's last constructed model and not this run's -- so a
        # switched run would keep budgeting against the model it left behind.
        window = self._window_for(model)
        if window:
            self.llm.max_input_tokens = window

        history = getattr(self, "_history_ref", None)
        if isinstance(history, list):
            self._switch_probes = _model_session.transcript_probes(
                history[self._switch_mark:])
            self._switch_mark = len(history)
        self._session, self._switch = self._open_session(reason)
        self._switch_pending = True
        if self._switch is None and previous is not None:
            # The key did not move: same provider, same model, same endpoint.
            # Nothing was switched, so nothing is recorded -- and the history is
            # put back, because dropping a model's own turns because somebody
            # re-selected it would cost a run its context for no event.
            self._switch_pending = False
            self._switch_probes = ()
            self._switch_mark = 0
        return self._switch

    def _window_for(self, model: str) -> int:
        """The new model's window: catalogue row, clamped by what it has refused.

        Both halves come from `llm.capabilities`, which owns them -- the
        registry/board lookup and the observed bracket. Re-deriving either here
        is the two-places-know-it defect that `active_window_tokens`'s own
        docstring is about.
        """
        try:
            from app.engines import llm_factory
            from app.engines.llm.capabilities import clamp_to_observed

            provider = llm_factory._resolve_provider(model) or "none"
            window = llm_factory._window_for(provider, model)
            if not window:
                return 0
            clamped, _why = clamp_to_observed(window, "catalogue")
            return int(clamped or window)
        except Exception:  # pragma: no cover - budgeting must never raise
            return 0

    def _session_block(self) -> Optional[dict[str, Any]]:
        """What the handoff tells the NEXT model about itself. None when unknown.

        The fit verdict is computed against the TURN's reachable set here rather
        than the floor, because by the time a handoff is rendered a prompt has
        been built and the real set is known -- and the reader of this block is
        about to receive that prompt, not a hypothetical minimal one.
        """
        if self._session is None:
            return None
        try:
            fit = _model_session.fits(
                self._session, self._reachable_this_turn or _ALWAYS_REACHABLE)
            block = dict(self._session.to_dict())
            block["fit"] = fit.report()
            block["unmeasured"] = self._session.unmeasured_fields()
            if self._switch is not None:
                block["switch"] = self._switch.to_dict()
            return block
        except Exception:  # pragma: no cover - a view must never fail a run
            logger.debug("could not describe the model session", exc_info=True)
            return None

    def _reading_ledger(self, steps: list[Step],
                        demoted: Collection[str] = ()) -> str:
        """WHICH BYTES OF EACH FILE THIS RUN HAS ALREADY READ, and which remain.

        THE ONE THING THAT MAKES A SMALL WINDOW WALK A LARGE CORPUS.

        Labrynn already handles DATA at enormous amplification: `payments.csv`
        is 5.9M tokens and never enters a prompt, because `profile_dataset` and
        `transform_data` COMPUTE over the file instead of reading it. The
        workspace holds ~12.5M tokens of material and a 131k window works over
        it fine.

        DOCUMENTS were the exception, and they were worse than 1x. An
        observation is capped at `observation_cap` and HISTORY keeps
        `_HISTORY_KEEP` turns, so text read at step 1 is gone by step 10 -- and
        the prompt's FILES tree lists names and sizes, never what was READ. So
        the run has no way to know it has already been here.

        MEASURED, DABstep 1273: FOUR byte-identical `read_file(fees.json,
        offset=0)` calls in one run on gpt-oss-20b, and three in another. Four of
        seven steps spent re-reading the same 6,000 characters, after which the
        run had nothing to stand on. The `_documents` affordance names this
        exact pathology in its own comment -- "text you read at step 1 is gone
        by step 10 and re-reading it costs the same steps again" -- and told the
        model to take notes, which is advice, and was ignored.

        SO THE HARNESS KEEPS THE NOTE. One line per file, rebuilt every turn
        from the run's own steps, so it never scrolls away: what has been read,
        and what has not. That turns a 22,127-character manual from four
        accidental re-reads into three deliberate pages, and it is what lets a
        131k window cover a corpus of any size systematically rather than by
        luck.

        Costs about a dozen tokens per file touched. Derived from `result.steps`,
        so it cannot invent a read that never happened.

        IT DID DRIFT ABOUT THE SIZE OF ONE, and this used to end "so it cannot
        drift from what actually happened". A page's WIDTH is a second fact and it
        was written down twice: the spans used `MAX_OBSERVATION_CHARS`, the delivery
        `observation_cap(self._window_tokens())`. VERIFIED on the 2768 artifact,
        offsets 0 / 28,604 / 57,208 -- three disjoint 6 KB slices of 85,812
        contiguous characters, ~45 KB of it listed UNREAD; and ONLY THE TAIL was
        reported, from `merged[-1][1]`.
        """
        cap = observation_cap(self._window_tokens())
        seen: dict[str, list[tuple[int, int]]] = {}
        for step in steps:
            if step.tool != "read_file" or not step.ok:
                continue
            path = str(step.args.get("path") or "")
            if not path:
                continue
            try:
                start = int(step.args.get("offset") or 0)
            except (TypeError, ValueError):
                start = 0
            # What the model was HANDED, not what the tool read off disk --
            # THE SAME CAP `delivered` APPLIES, because it is the same cut.
            end = start + min(len(str(step.observation or "")), cap)
            seen.setdefault(path, []).append((start, end))
        if not seen:
            return ""

        lines: list[str] = []
        for path, spans in sorted(seen.items()):
            merged: list[list[int]] = []
            for start, end in sorted(spans):
                if merged and start <= merged[-1][1]:
                    merged[-1][1] = max(merged[-1][1], end)
                else:
                    merged.append([start, end])
            try:
                size = wt.resolve_in_project(self.project_id, path).stat().st_size
            except Exception:
                size = 0
            covered = ", ".join(f"{a:,}-{b:,}" for a, b in merged)
            # EVERY HOLE, NOT JUST THE LAST: the complement of the spans.
            gaps = [(a[1], b[0]) for a, b in zip(merged, merged[1:])]
            if size and merged[-1][1] < size:
                gaps.append((merged[-1][1], size))
            if gaps:
                rest = ("  UNREAD: "
                        + ", ".join(f"{a:,}-{b:,}" for a, b in gaps)
                        + f" (read_file offset={gaps[0][0]})")
            elif size:
                rest = "  (whole file seen)"
            else:
                rest = ""
            # THE HALF THAT STOPS THIS LINE LYING. `demote_finished_reads` gave the
            # middle of this read back to the window, so "you already have it"
            # is now false for this file — and a ledger that misrepresents what
            # the agent holds is worse than the full text. That sentence is not
            # a principle borrowed from elsewhere: it is this function's own
            # measured defect, where 45 KB the run was holding was listed
            # UNREAD. Same shape, opposite direction, so it is named here.
            if path in (demoted or ()):
                lines.append(
                    f"  {path}: read {covered} — the text of that span is NO "
                    f"LONGER in HISTORY (an excerpt of it is). Re-read it with "
                    f"read_file offset={merged[0][0]} if you need it again.{rest}")
            else:
                lines.append(f"  {path}: read {covered}{rest}")
        # THE EXCEPTION CLAUSE IS PAID ONLY WHEN THERE IS AN EXCEPTION. On a
        # turn where nothing was demoted the sentence is the original one, to
        # the byte -- a budget governor that charges 15 tokens a turn for a
        # caveat that is false on most of them is spending what it came to save.
        head = ("ALREADY READ THIS RUN — do not read these bytes again unless a "
                "line below says the text has left the window; otherwise they "
                "taught you what they were going to:\n"
                if any(p in (demoted or ()) for p in seen) else
                "ALREADY READ THIS RUN — do not read these bytes again, they "
                "taught you what they were going to:\n")
        return head + "\n".join(lines)

    #: How many distinct attempts the ledger shows. The most recent, because an
    #: old dead end matters less than the one the run is circling now.
    _ATTEMPTS_SHOWN = 10
    #: How much of an argument set identifies an attempt in the line.
    _ATTEMPT_LABEL_CHARS = 90

    def _attempt_ledger(self, steps: list[Step]) -> str:
        """WHAT THIS RUN HAS ALREADY TRIED, and what came back.

        `recovery.restated` catches a repeated FAILURE. Nothing catches a
        repeated SUCCESS, and a successful repeat is pure waste: the answer is
        already in hand and the step is spent fetching it again.

        MEASURED, across today's runs on gpt-oss-20b:
          * four byte-identical `read_file(fees.json, offset=0)` calls in one
            run -- four of seven steps, after which it had nothing to stand on;
          * `search_files(payments.csv, ...)` twice in a row, then a search of
            the whole workspace, on a task whose answer was in a file it never
            opened.

        Neither was an error, so nothing objected. The observation that held the
        first result had simply scrolled out of the history window, and the run
        could no longer tell that it had been here.

        SO THE HARNESS REMEMBERS. One line per DISTINCT attempt, with how many
        times it was made and what it returned, rebuilt every turn from the
        run's own steps -- so unlike an observation it cannot scroll away. The
        OUTCOME is the load-bearing half: "you did this and got nothing" is what
        makes repeating it visibly pointless, where a bare list of past actions
        just reads as history.

        `read_file` is deliberately absent: `_reading_ledger` reports it by BYTE
        RANGE, which says which part of a file remains unread as well as which
        part was seen. Two lines about the same call would crowd the prompt and
        eventually disagree.
        """
        seen: dict[tuple[str, str], dict[str, Any]] = {}
        for step in steps:
            tool = str(step.tool or "")
            if not tool or tool in ("read_file", "finish"):
                continue
            # `meaningful_args`, so a call that changes only an EMPTY argument
            # stays the same call and keeps its repeat count. See that helper.
            args = meaningful_args(step.args)
            try:
                label = json.dumps(args, sort_keys=True, default=str)
            except Exception:
                label = str(args)
            key = (tool, label)
            entry = seen.setdefault(
                key, {"n": 0, "ok": step.ok, "outcome": "", "varied": False})
            entry["n"] += 1
            entry["ok"] = step.ok
            # The LAST outcome for this call, because a retry that finally
            # worked is the state the run is actually in.
            body = str(step.observation or "").strip().replace("\n", " ")
            outcome = (
                (str(step.error_class or "failed") + ": " + body[:70]) if not step.ok
                else body[:70]
            )
            # DID THE REPEAT ACTUALLY RETURN THE SAME THING? The warning below
            # asserted it had, of every repeat. After a fail-then-succeed that
            # claim is FALSE, and it is false about the one attempt that WORKED
            # — "repeating this changes nothing" pointed at the change. So
            # whether the outcomes agreed is recorded rather than assumed.
            if entry["n"] > 1 and outcome != entry["outcome"]:
                entry["varied"] = True
            entry["outcome"] = outcome
        if not seen:
            return ""

        # AND THE SAME TOOL ON THE SAME FILE, however the arguments differ.
        #
        # Keying on exact arguments catches a literal repeat and misses the
        # commoner waste: the same idea tried four ways. MEASURED, DABstep 1681
        # -- four `transform_data` calls on `payments.csv`, each with a
        # different `output_path`, plus three `run_python`, hunting for fee IDs
        # in a file whose fields do not include one. Every call SUCCEEDED, so
        # nothing objected; the run simply ran out of steps with two
        # measurements to its name.
        #
        # A count per (tool, file) is not advice about what to do instead -- it
        # is the run's own history, in the one form that makes a wrong plan
        # visible while there are still steps left to change it.
        by_target: dict[tuple[str, str], int] = {}
        for step in steps:
            tool = str(step.tool or "")
            target = str((step.args or {}).get("path") or "")
            if tool and target and tool != "read_file":
                by_target[(tool, target)] = by_target.get((tool, target), 0) + 1
        heavy = {k: n for k, n in by_target.items() if n >= 3}

        # THE WARNING IS ABOUT WHAT IS ON SCREEN. `repeated` was computed over
        # every attempt ever made while the lines are the last `_ATTEMPTS_SHOWN`
        # by FIRST insertion, so a run whose only repeat had scrolled off was
        # still told "the x-marked calls…" with no x anywhere on the board — a
        # pointer to a line it cannot see. Both come off the same slice now.
        shown = list(seen.items())[-self._ATTEMPTS_SHOWN:]
        lines: list[str] = []
        for (tool, label), entry in shown:
            times = f" x{entry['n']}" if entry["n"] > 1 else ""
            short = label if len(label) <= self._ATTEMPT_LABEL_CHARS else (
                label[:self._ATTEMPT_LABEL_CHARS] + "…")
            lines.append(f"  {tool}{times} {short}\n      -> {entry['outcome']}")
        repeated = [e for _, e in shown if e["n"] > 1]
        stuck = [e for e in repeated if not e["varied"]]
        warning = ""
        if stuck:
            warning = (
                "\n  ^ the x-marked calls were made more than once and returned the "
                "same thing each time. Repeating one spends a step and changes "
                "nothing; if it did not answer the question, a DIFFERENT call is "
                "the only thing that will."
            )
        elif repeated:
            warning = (
                "\n  ^ the x-marked calls were made more than once and did NOT "
                "return the same thing each time — the outcome shown is the LAST "
                "one. Read it before repeating: what a retry has already fixed "
                "does not need fixing again."
            )
        if heavy:
            worked = ", ".join(
                f"{tool} on {target} x{n}" for (tool, target), n in
                sorted(heavy.items(), key=lambda kv: -kv[1])[:3]
            )
            warning += (
                f"\n  ^ {worked}. That file has taken most of this run's steps. "
                "If the answer were in it you would have it by now — check "
                "whether the FIELDS you need are actually there (the file list "
                "above names them) before spending another step on it."
            )
        return "ALREADY TRIED THIS RUN:\n" + "\n".join(lines) + warning

    def _unresolved_notes(self, steps: list[Step], limit: int = 3) -> str:
        """Warnings the harness already MEASURED that the run never acted on.

        THE BUG THIS FIXES IS ABOUT BUDGET, NOT ABOUT ANY ONE TOOL. A finish may
        be refused at most ONCE in a run -- deliberately, because a run near its
        step ceiling cannot afford to be sent back twice -- and that single
        bounce was spent on the FIRST blocker found. A run with two problems was
        told about one of them, fixed exactly that, and shipped the other.

        MEASURED, DABstep 1273 on gpt-oss-120b. At its first finish the run had
        BOTH written its own formula AND filtered a rules table in a way that
        dropped every unscoped rule. The formula gate fired, the model obeyed it
        precisely -- read the manual, recomputed -- and returned 0.117667 against
        a true 0.120132, because nothing had ever mentioned the second problem.
        The model was not careless; the harness only asked for one fix.

        THIS ADDS NO NEW REFUSAL, and that is the point. It cannot block a run
        that would previously have passed, so no user is stopped more often than
        before. It only makes a bounce that is ALREADY happening carry
        everything the harness knows, which is free.

        GENERIC BY CONSTRUCTION: any observation line beginning `NOTE —` is a
        measurement the harness volunteered about a step, from any tool. There
        is no list of which notes matter, so a note added anywhere in the engines
        is surfaced here on the day it is written.
        """
        seen: list[str] = []
        for step in steps:
            if not step.ok:
                continue
            for line in str(step.observation or "").splitlines():
                stripped = line.strip()
                if stripped.startswith("NOTE —") and stripped not in seen:
                    seen.append(stripped)
        if not seen:
            return ""
        shown = seen[-limit:]
        return (
            "\n\nALSO UNRESOLVED — the harness measured these during the run and "
            "nothing addressed them:\n"
            + "\n".join(f"  • {n[:400]}" for n in shown)
            + "\nIf one of them changes your answer, fix it in the same pass. "
            "You are not being stopped again."
        )

    #: Answers that assert nothing matched. A rules table is where these are
    #: most often wrong, and wrong in one specific direction.
    #: NO DOMAIN WORDS. This list read "no fee", "no rule" in its first version
    #: -- vocabulary borrowed from the benchmark that exposed the defect, which
    #: would have fired on DABstep and been dead weight on a genomics or finance
    #: workspace. What is general about a negative answer is its GRAMMAR: a
    #: refusal to answer, a nothing, or an empty collection. The subject noun is
    #: never the harness's business.
    #: THE ABSTENTION GRAMMAR BELONGS HERE TOO. The first four entries are how
    #: a run says "nothing matched"; the last three are how it says "I did not
    #: find out", which `_abstained_on_a_measurement` refuses when the run
    #: measured it anyway. Same list because it is the same grammar — a refusal
    #: to answer — and a second copy would be a second opinion about it.
    _NEGATIVE_ANSWERS = (
        "not applicable", "n/a", "none", "no match", "nothing match",
        "nothing found", "no results", "no rows", "no records",
        "does not apply", "not found", "[]", "{}", "empty",
        "could not determine", "unable to determine", "cannot be determined",
    )

    def _grounded_absence_answer(self, answer: str, gate: Any) -> bool:
        """A grounded negative result is a finding even if the model forgot the flag."""
        flat = str(answer or "").strip().lower()
        if not flat or not self.ledger.has_grounding:
            return False
        if not any(token in flat for token in self._NEGATIVE_ANSWERS):
            return False
        if gate is not None and self._unsupported_claims(gate):
            return False
        return True

    #: DECIMALS ONLY, and at least two places. A computed quantity is what can
    #: meaningfully be superseded.
    #:
    #: Integers were included at first and are actively wrong here, in two ways.
    #: `2023` is a YEAR and got traced as a measurement replaced by `2024`. And
    #: a row count SHOULD differ between steps -- 123 rows before a filter, 144
    #: after -- so treating a later count as superseding an earlier one would
    #: refuse correct answers on almost every run that filters anything.
    #:
    #: A decimal with two or more places is a derived figure: a mean, a rate, a
    #: coefficient. When one of those is recomputed and comes out different, the
    #: earlier value really has been replaced, which is the only case this gate
    #: is about.
    _TRACEABLE_FIGURE = re.compile(r"-?\d+\.\d{2,}")

    def _answer_quotes_a_superseded_figure(
        self, steps: list[Step], answer: str,
    ) -> str:
        """Trace every figure in the answer back to the step that produced it.

        THE GATE ABOVE ASKS THE WRONG QUESTION ON ITS OWN.
        `AntiHallucinationEngine` asks whether a figure appears in the evidence.
        A STALE figure does appear -- it was genuinely measured, earlier, before
        the run corrected itself -- so it passes a grounding check while being
        exactly wrong.

        MEASURED, DABstep 1273 on gpt-oss-120b. The run computed 4.917154 from a
        formula it invented, was refused, READ THE MANUAL AS INSTRUCTED,
        recomputed correctly, and then answered 4.917154 -- the number it had
        already been told was void. Every gate passed: the figure was in the
        ledger, the method had been corrected, the documents had been read. The
        answer was simply the wrong one of the two.

        SO THIS TRACES FORWARD FROM THE FIGURE. A figure quoted from step i is
        superseded when a LATER step ran the same tool and produced a different
        one: the run recomputed, and the answer did not follow. That is a fact
        about this run's own steps -- no domain knowledge, no thresholds, and
        nothing about what the figure MEANS.

        NARROW ON PURPOSE. It requires a later step with the SAME TOOL and a
        DIFFERENT figure, so a run that measured several distinct quantities is
        untouched, and so is one whose recomputation agreed. Small integers are
        excluded because counts, years and indices recur everywhere and tracing
        them yields noise rather than provenance.
        """
        quoted = set(self._TRACEABLE_FIGURE.findall(str(answer or "")))
        if not quoted:
            return ""

        # Every grounding step, in order, with the figures it produced.
        produced: list[tuple[int, str, set[str]]] = []
        for i, step in enumerate(steps):
            if not step.ok or step.tool not in _GROUNDING_TOOLS:
                continue
            figures = set(self._TRACEABLE_FIGURE.findall(str(step.observation or "")))
            if figures:
                produced.append((i, step.tool, figures))
        if len(produced) < 2:
            return ""

        stale: list[str] = []
        for figure in sorted(quoted):
            origin = next((p for p in produced if figure in p[2]), None)
            if origin is None:
                continue  # not from a measurement; the grounding gate owns that
            index, tool, _ = origin
            later = [
                p for p in produced
                if p[0] > index and p[1] == tool and figure not in p[2]
            ]
            if not later:
                continue
            newest = later[-1]
            candidates = sorted(newest[2] - {figure})[:3]
            stale.append(
                f"{figure} came from step {index + 1} ({tool}); step "
                f"{newest[0] + 1} ran {tool} again and produced "
                + (", ".join(candidates) if candidates else "something else")
                + " instead"
            )
        if not stale:
            return ""
        return (
            "REFUSED. Your answer quotes a figure your own run superseded.\n\n"
            + "\n".join(f"    {s}" for s in stale[:3])
            + "\n\nA later measurement replaced an earlier one and the answer "
            "kept the earlier. Both are in the evidence, so nothing else here "
            "could catch it -- only the ORDER tells them apart.\n\n"
            "Report the figure from the LAST run of that tool, or say why the "
            "earlier one is the right one. Finishing again with the same number "
            "and no reason is not available."
        )

    def _finish_with_no_answer(self, action: dict[str, Any], answer: str) -> str:
        """A finish carrying no answer is not a finish.

        NOTHING ENFORCED THIS. `finish` was accepted whenever the model named
        it, and the run was recorded `complete` with an empty answer -- a
        success with no content, which is the shape this codebase refuses
        everywhere else.

        MEASURED, DABstep 1681 on gpt-oss-20b. The finish turn spent 12,748 of
        its 12,800 output tokens on reasoning and emitted 159 characters:

            {"thought":"No fee ID matches the payment attributes for
             Belles_cookbook_store on day 10 of 2023, so the answe

        -- cut off before the `answer` field existed. The run reported
        `status=complete, stopped=finished` and returned nothing. Six steps of
        real work, filed as a successful run with no result.

        It also silently disabled the other gates: every one of them inspects
        the ANSWER, and there was no answer to inspect. A truncated finish was
        the one way to walk past all of them at once.

        NO ADVICE ABOUT LENGTH. This refusal used to end "keep it SHORT, a long
        `thought` is what crowded the answer out" -- a plea, in a codebase whose
        every measurement today says pleading does not work. It was also wrong
        about whose job it was: a model writing an explanation cannot know it is
        about to run out of room. The fix is that `answer` is now emitted BEFORE
        `thought` in the schema, so a cut reply loses the narration instead of
        the result. See the field-order note in `compressed_action_schema`.

        `unanswerable` is NOT an exemption. The schema's own description says
        the answer is still required, and this file already argues why --
        "cannot be answered" without saying what is missing is a shrug, not a
        finding. So that path must state what it looked for and what was absent.

        AND THE PREDICATE DID NOT ENFORCE THAT. `if answer.strip(): return ""`
        asks whether the field is non-empty, which the bare string
        `Not Applicable` satisfies -- so the one gate written to catch a
        content-free abstention was walked past by the canonical spelling of
        one.

        MEASURED over a 62-run batch: 17 runs (27%) returned an
        abstention-shaped answer and exactly ONE of them (DABstep 2564) had
        established an absence. Eleven were give-ups -- 2520 at two steps, 1712
        at one, 2550 read every file and computed nothing -- and every one was
        accepted, because the only question asked was whether the string was
        empty.

        SO IT ASKS THE LEDGER. Every other gate in this file judges the ANSWER
        against the ledger; none judges the LEDGER against the QUESTION, which
        is why "there is no answer in this data" and "I have no answer" are the
        same string to the harness. An absence is a claim ABOUT THE DATA exactly
        as much as a figure is, and it was the only claim accepted with zero
        evidence. `GateResult.vacuous` is the existing name for "nothing
        checkable in this text" -- it was already being computed on this very
        path and thrown away -- so an abstention that names no file, no field
        and no number is refused, and one that names them passes untouched.

        NO FRICTION ON AN HONEST ABSTENTION, which is the constraint that
        shapes the predicate. `_gate_refusal` is right that an abstention the
        harness argues a model out of becomes a confident guess, and DABstep 70
        is what that costs. 2564 names the file and the field it looked in and
        passes; 1763 names seven sandbox tracebacks and passes. What is refused
        is a text with nothing in it to check.
        """
        unanswerable = bool(action.get("unanswerable"))
        if answer.strip():
            if not unanswerable:
                return ""
            # ONLY WHERE THE FLOOR IS NOT ALREADY STANDING. A run with an EMPTY
            # ledger is settled by `ungrounded` a few lines below this gate's
            # caller: it is filed `failed`, the answer is preserved verbatim,
            # and no bounce is spent. Refusing there would spend the bounce to
            # reach an outcome already reached, and on a script with nothing
            # left to say it would DESTROY the answer — which is the "absence
            # is a real value" rule this file keeps. So this gate is aimed at
            # the case the floor cannot see: a run that DID observe something
            # and then abstained with nothing in the abstention.
            if not self.ledger.has_grounding:
                return ""
            if not AntiHallucinationEngine.check(answer, self.ledger).vacuous:
                return ""
            return (
                "REFUSED. You declared the question unanswerable, and the answer "
                "names nothing the harness can check — no file, no field, no "
                "figure.\n\n"
                "Declaring the question unanswerable is a finding, and a finding "
                "has to say WHAT IS MISSING: which file or field you looked for, "
                "and what was not there. An absence is a claim about the data, "
                "and it is held to the same evidence as any other claim. Write "
                "that in `answer` and finish again.\n\n"
            )
        return (
            "REFUSED. You called finish with no `answer`.\n\n"
            + ("Declaring the question unanswerable is a finding, and a finding "
               "has to say WHAT IS MISSING: which file or field you looked for, "
               "and what was not there. Write that in `answer` and finish "
               "again.\n\n" if unanswerable else
               "Whatever you concluded did not survive into the `answer` field "
               "-- most often because the reply ran out of room mid-object. "
               "State the result in `answer`, briefly, and finish again.\n\n")
        )

    def _abstained_against_the_profile(self, answer: str) -> str:
        """The answer says the data does not carry X. The profile says it does.

        THE THIRD GATE ON A NON-ANSWER, and the one the other two cannot reach.
        `_finish_with_no_answer` makes an abstention NAME the field it looked
        for; `_abstained_on_a_measurement` catches an abstention over a
        completed test. Neither asks whether the named field is actually
        missing — so an abstention that names a column the run PROFILED AT STEP
        ZERO satisfied both, and was delivered with the gate's highest
        confidence.

        MEASURED at 79b801c over 10 traced runs: two abstentions denied a field
        the run's own record settles, and the honest refusal in the same batch
        returned the identical verdict shape. A true "I cannot" and a false one
        were the same string to this harness.

        IT IS NOT A LONGER PROMPT. The refusal carries the PROFILE ROW, which
        the model cannot get wrong and cannot argue with — not advice to go and
        check. And it fires ONLY on `Verdict.CONTRADICTED`, so an honest
        refusal, whose absence claim comes back UNVERIFIABLE, is never argued
        with: `_gate_refusal` is right that an abstention the harness talks a
        model out of becomes a confident guess.
        """
        if not answer.strip():
            return ""
        refuted = [
            v for v in AntiHallucinationEngine.check(answer, self.ledger).verdicts
            if v.claim.kind is ClaimKind.ABSENCE and v.blocks
        ]
        if not refuted:
            return ""
        rows = "\n".join(f"  - {v.reason}" for v in refuted[:3])
        return (
            "REFUSED. You reported that the data does not carry something, and "
            "this run's own recorded profile says it does.\n\n"
            f"{rows}\n\n"
            "A column you were told about is not a column that is missing. Use "
            "it and answer the question, or — if it cannot answer the question "
            "for a reason other than not existing — say what that reason is. "
            "Finish again.\n\n"
        )

    #: Verdicts that SETTLED the claim. Every one of these is a result, and two
    #: of them are results the model is most likely to mistake for nothing.
    _SETTLED_VERDICTS = (
        "supported", "refuted", "null_established", "supported_in_sample_only",
    )

    @staticmethod
    def _unread_output(steps: list["Step"]) -> list[tuple["Step", list[str]]]:
        """Files this run WROTE and then never opened, newest last.

        The signal behind `_abstained_on_a_measurement`'s second exit, and the
        reason it is this rather than "the run called run_python": a script that
        printed its answer into the observation has already told the model, and
        bouncing that would refuse a run that did everything right. A script
        whose answer went to DISK told the model only that a file exists.

        MEASURED, DABstep 1464. The observation read "Wrote 416 ids to
        fee_ids.txt" -- the count, not the ids. The model never saw the answer,
        never read the file back, and filed "Not Applicable" over 416 correct
        ids sitting on disk.

        REPORTED, NOT GUESSED. `Step.produced` is populated from what each tool
        says it wrote, so this does not re-derive authorship from the filesystem
        -- and a file named in a later step's arguments counts as read, however
        it was read, because `read_file`, `inspect_rows`, `profile_dataset` and
        a second script all legitimately open one.
        """
        opened: set[str] = set()
        for s_ in steps:
            for value in _recovery.meaningful_args(getattr(s_, "args", None) or {}).values():
                for leaf in (value if isinstance(value, (list, tuple)) else [value]):
                    name = str(leaf).replace("\\", "/").rsplit("/", 1)[-1].strip()
                    if name:
                        opened.add(name)
        out: list[tuple[Step, list[str]]] = []
        for s_ in steps:
            if not getattr(s_, "ok", False):
                continue
            wrote = [str(f) for f in (getattr(s_, "produced", None) or [])]
            unread = [f for f in wrote
                      if str(f).replace("\\", "/").rsplit("/", 1)[-1] not in opened]
            if unread:
                out.append((s_, unread))
        return out

    #: How much of an unreported artifact travels back with the run. A ceiling,
    #: not an allow-list: the previous round's suffix gate refused a correct
    #: answer for being a `.txt`, and a rule that reads the NAME of a file to
    #: decide whether its contents matter is that mistake restated. What is
    #: quoted is decided by whether the bytes are text and how many there are.
    _ARTIFACT_QUOTE_BYTES = 2000

    @staticmethod
    def _quote_artifact(path: "pathlib.Path") -> str:
        """One produced file, rendered for a reader, whatever it turns out to be.

        Three outcomes and none of them raises: the workspace is the user's own
        directory, a file can be gone or locked by the time the run ends, and
        the last thing a failed run should do is fail differently.
        """
        name = getattr(path, "name", str(path))
        try:
            raw = path.read_bytes()
        except Exception:
            return f"  {name} — this run wrote it, and it could not be read back"
        head = raw[:AgentLoop._ARTIFACT_QUOTE_BYTES]
        try:
            text = head.decode("utf-8")
        except UnicodeDecodeError:
            return f"  {name} — {len(raw)} bytes, not text, so it is not quoted here"
        if not text.strip():
            return f"  {name} — {len(raw)} bytes, empty"
        more = " (truncated)" if len(raw) > len(head) else ""
        return f"  {name}{more}:\n" + "\n".join(
            "    " + line for line in text.splitlines()[:40])

    def _unreported_output(self, result: "LoopResult") -> str:
        """What this run produced and never said, written by the harness.

        THE DEFECT, MEASURED at the working tree. A run computed the answer,
        wrote it to a file and finished with a non-answer.
        `_abstained_on_a_measurement` fired exactly as designed, named the file,
        and spent the run's one abstention bounce asking the model to read it
        back. The model repeated the non-answer, and the run shipped it — with
        the answer sitting in the workspace, unread and unmentioned.

        SO THE ASK IS NOT THE FIX, BECAUSE THE ASK IS THE WHOLE MECHANISM. Every
        remedy in this file is a refusal routed back through the model on a
        one-shot budget, and two of the three observed instances ended at a STEP
        CEILING, where there is no turn left to ask in and the artifact is lost
        with the process. A result the run produced is not the model's to
        withhold; delivering it is the harness's job, exactly as `usage` is.

        IT IS NOT A GATE AND CANNOT BECOME ONE. It blocks nothing, certifies
        nothing, changes no stop reason and reaches no run that REPORTED an
        answer — which is what keeps it off the logs, plots and scratch files
        that every successful run leaves behind. It appends, after the model's
        words, through the same `"\\n\\n---\\n"` seam the adjudication block uses
        and that `run_health._model_part` already skips, so certification and
        health read the model's own text exactly as before.
        """
        from app.run_health import reported_an_answer

        held = self._unread_output(result.steps)
        if not held or reported_an_answer(result.answer):
            return ""
        try:
            root = wt.project_root(self.project_id, create=False)
        except Exception:  # pragma: no cover - never worth the run
            return ""
        names = [root / f for _, files in held for f in files]
        # NEWEST THREE, the same bound `_abstained_on_a_measurement` puts on the
        # same list. `result.answer` is a field a UI renders whole, and a run
        # that wrote forty scratch files would otherwise deliver forty of them.
        rest = len(names) - 3
        quoted = [self._quote_artifact(p) for p in names[-3:]]
        if rest > 0:
            quoted.append(f"  and {rest} more file(s) this run wrote and never read back")
        return (
            "THIS RUN PRODUCED OUTPUT IT NEVER REPORTED. The harness is showing "
            "it because the run ended without an answer; it has not been checked "
            "and nothing here is a finding.\n"
            + "\n".join(quoted)
        )

    def _abstained_on_a_measurement(self, steps: list[Step], answer: str) -> str:
        """Refuse ONCE: "I could not determine" from a run that determined it.

        THE OTHER DIRECTION OF THE SAME MISCALIBRATION. `_finish_with_no_answer`
        above catches an abstention that rests on nothing. This catches one that
        rests on something -- a completed measurement the run then reported as
        no answer at all, which is the single failure mode this engine exists to
        avoid.

        MEASURED, BLADE `reading`. Four steps: the dyslexic subset filtered to
        438 rows, a hypothesis pre-registered, `test_hypothesis` run, a verdict
        returned with r = -0.019, p = 0.6965 and an explicit power statement.
        The answer was "I could not determine whether the Reader View layout
        improves reading speed for individuals with dyslexia from the available
        data", filed `unanswerable`. It had determined it: the effect is not
        there, at an n that could have seen 0.13. Two more in the same sample --
        `boxes` (n = 629, multivariate, controls=['culture'], a STABLE reversal
        verdict) and `hurricane` (masfem -> ndam15, n = 94,
        controls=['category','wind'], run successfully TWICE) -- abstained on
        top of finished models.

        A REFUTED PRE-REGISTERED HYPOTHESIS IS A RESULT. `_adjudication_refusal`
        already fires on one, and it was only ever aimed at the other side of
        the claim: it stops a refutation being reported as a CONFIRMATION, and
        nothing stopped it being reported as NOTHING AT ALL. This closes that
        side, which is why the two are asked together and carried in one
        refusal.

        WHAT IT WILL NOT DO is argue an honest abstention into a guess. The
        refusal names two exits and both are accepted: report the result, or say
        what the question needs that this measurement does not give. A run that
        measured the wrong thing takes the second exit in one sentence and ships
        -- that sentence is the finding DABstep 70 needed and did not write.
        """
        flat = str(answer or "").strip().lower()
        if not flat or not any(n in flat for n in self._NEGATIVE_ANSWERS):
            return ""

        measured = [
            s for s in steps
            if s.ok and _GROUNDING_TOOLS.get(s.tool) is EvidenceKind.STATISTICAL_TEST
        ]
        settled = [
            a for a in self.adjudications.values()
            if str(getattr(a, "standing_verdict", "")) in self._SETTLED_VERDICTS
        ]
        # A COMPUTATION IS NOT ONLY A STATISTICAL TEST.
        #
        # The two lists above ask "did this run perform a hypothesis test?" The
        # question this gate means to ask, and the one its own docstring states,
        # is "did this run determine the thing it now says it could not
        # determine?" Those are the same question for an analysis task and
        # completely different ones for a lookup.
        #
        # MEASURED, DABstep 1464 ("which fee IDs apply to account_type = R and
        # aci = B"). Step 2 ran a script that wrote 416 ids to `fee_ids.txt`.
        # The expected answer is 416 ids. The sets match EXACTLY -- no misses,
        # no extras. The run then answered "Not Applicable" and finished, and
        # this gate never fired, because `run_python` is not in
        # `_GROUNDING_TOOLS` at all. The whole DABstep family answers in a
        # sandbox script, so the gate was structurally blind to every one.
        #
        # THE FILE IT NEVER READ BACK is the tightest available signal, and the
        # harness already records it: `Step.produced` carries what each step
        # wrote, REPORTED by the tool rather than guessed. A run holding output
        # it produced and never opened, while saying it could not determine an
        # answer, is holding its own answer.
        produced_and_unread = self._unread_output(steps)
        if not measured and not settled and not produced_and_unread:
            return ""

        # SAY WHICH IT WAS. "measured" is the sentence this gate was written
        # for and the one a completed statistical test earns; "computed" is
        # the new case, a result the run wrote to a file and never opened. A
        # refusal that describes the CLASS rather than the instance makes a
        # model guess at what it did wrong -- and the old wording is what
        # `test_an_abstention_is_a_claim_about_the_data` reads out of the
        # prompt the model actually received, which is a fair thing to pin.
        verb = "measured" if (measured or settled) else "computed"
        held: list[str] = []
        for step, files in produced_and_unread[-3:]:
            held.append(
                f"  - step {step.index} ({step.tool}) wrote "
                + ", ".join(files)
                + " and nothing has read it back"
            )
        for step in measured[-3:]:
            head = str(step.observation or "").strip().splitlines()
            held.append(f"  • {step.tool}: {head[0][:160] if head else '(no output)'}")
        for a in settled[-3:]:
            held.append(f"  • {a.headline()} — {str(a.reason)[:160]}")

        return (
            f"REFUSED. You {verb} something and then reported no answer.\n\n"
            "This run is holding its own result:\n"
            + "\n".join(held)
            + "\n\nAn abstention says THE DATA CANNOT ANSWER THE QUESTION. That is "
            "a claim about the data, and a test that ran and returned a verdict "
            "contradicts it. Two exits are open and there is no third:\n"
            "  1. REPORT THE RESULT. A pre-registered hypothesis that was REFUTED "
            "is a result — \"no effect\" is an answer. So is a null, and so is an "
            "inconclusive test, provided you state the effect size this n could "
            "have detected. Give the statistic, its n and its p-value, and say "
            "what it means for the question.\n"
            "  2. SAY WHY THIS MEASUREMENT DOES NOT ANSWER THE QUESTION ASKED. "
            "Name what the question needs and this test does not give — a column "
            "that is absent, an adjustment you could not make, a population it "
            "does not cover. That is a finding, it is accepted, and it takes one "
            "sentence.\n\n"
            "What is not available is finishing with neither.\n\n"
        )

    def _nothing_matched_a_rules_table(self, steps: list[Step], answer: str) -> str:
        """Refuse ONCE: "nothing matched" against a table of constraints.

        THE SAME DEFECT AS `sensitivity`, REACHED BY ANOTHER ROUTE. That one
        fires on a `filter` op and re-runs it under the other reading. But the
        error is not about an operation -- it is about how a table of RULES is
        read -- and a run can arrive at it with any tool.

        MEASURED, DABstep 1681 on gpt-oss-20b. Twelve steps, the right files
        opened, and it finished with:

            "No fee rule in fees.json matches merchant_category_code 5942, so
             no applicable fee IDs"

        It had used `search_files` -- a text search -- so no filter existed for
        `sensitivity` to re-run. And the conclusion is false: ZERO rules name
        5942, while 127 leave `merchant_category_code` UNSET, and an unset
        constraint applies to every value. The true answer is ten fee IDs.

        ON 1273 THE SAME MISREADING COST 2% of a number. Here it costs the whole
        answer, which is the more dangerous shape: a confident "nothing applies"
        reads as a finding rather than as an error.

        SO THE GUARD IS ON THE CONCLUSION, not on the operation. A negative
        answer is the one case where an unset constraint changes everything, and
        it is cheap to check: count the open cells in the file the run actually
        used. Narrow on purpose -- a negative answer with no rules-shaped file
        in play is left entirely alone.
        """
        flat = str(answer or "").strip().lower()
        if not flat or not any(n in flat for n in self._NEGATIVE_ANSWERS):
            return ""

        for path, open_cols, rows, _frame in self._rules_tables_touched(steps):
            listed = ", ".join(
                f"{c} ({n} of {rows} rows)"
                for c, n in sorted(open_cols.items(), key=lambda x: -x[1])[:4]
            )
            return (
                "REFUSED. You are answering that nothing matches, and the file "
                f"you matched against is a RULES TABLE.\n\n"
                f"    {path} — columns left UNSET: {listed}\n\n"
                "An empty cell there does NOT mean the rule failed your test. It "
                "means the rule is NOT SCOPED by that column, so it applies to "
                "EVERY value of it — including yours. Matching only rows that "
                "name your value exactly will find nothing and report nothing, "
                "which is what you are about to do.\n\n"
                "Re-match treating an empty cell as a match, then finish. "
                "transform_data with op 'match_rules' and `selectors` does "
                "exactly this. If the answer really is none, say so and finish "
                "again — you will not be stopped twice."
            )
        return ""

    @staticmethod
    def _keys_named_in(frame: Any, answer: str) -> int:
        """How many of this frame's KEY values the answer names.

        A key column is one whose values are unique across the frame -- an id,
        a code, a slug. Reading the answer against the file's own values is
        what makes this general: a selection is a selection whether its members
        are `3, 12, 40`, `GOLD-A, GOLD-B` or `beta_ui, new_checkout`.
        """
        import re as _re

        said = str(answer or "")
        tokens = {t.strip().strip(".,;:()[]'\"").lower()
                  for t in _re.split(r"[\s,;]+", said) if t.strip()}
        if not tokens:
            return 0
        best = 0
        for col in frame.columns:
            try:
                values = frame[col].dropna()
                if values.empty or values.nunique() != len(frame):
                    continue
                named = {str(v).strip().lower() for v in values} & tokens
            except Exception:
                continue
            best = max(best, len(named))
        return best

    def _rules_tables_touched(
        self, steps: list[Step]
    ) -> list[tuple[str, dict[str, int], int, Any]]:
        """(path, unset columns, row count, frame) for each rules-shaped file read."""
        import pandas as pd

        from app.engines.data_engine import is_rules_table

        found: list[tuple[str, dict[str, int], int, Any]] = []
        touched = [str(s.args.get("path") or "") for s in steps
                   if s.ok and s.args.get("path")]
        for path in dict.fromkeys(reversed(touched)):
            try:
                resolved = wt.resolve_in_project(self.project_id, path)
                if resolved.suffix.lower() not in (".json", ".csv", ".jsonl"):
                    continue
                frame = (pd.read_json(resolved) if resolved.suffix.lower() == ".json"
                         else pd.read_csv(resolved))
            except Exception:
                continue
            if frame.empty:
                continue
            open_cols = is_rules_table(frame)
            if open_cols:
                found.append((path, open_cols, len(frame), frame))
        return found

    #: Key values the answer must name before it counts as a selection. One is
    #: a lookup.
    _A_SELECTION_NAMES = 2

    def _selected_from_a_rules_table(self, steps: list[Step], answer: str) -> str:
        """Refuse ONCE: a selection out of a rules table, matched strictly.

        `_nothing_matched_a_rules_table` is the same defect with a NEGATIVE
        conclusion, and its docstring says the guard belongs on the conclusion
        rather than the operation. It recognised only one conclusion shape.

        MEASURED, DABstep 1480. "Which fee IDs apply to account_type = H and
        aci = D?" The run loaded fees.json in `run_python`, required both
        columns to name the value, and answered eight ids. The gold is
        twenty-eight. Its eight are exactly the strict-match set -- verified by
        recomputing both readings -- and every id it dropped belongs to a rule
        that leaves one of those columns UNSET, which means it applies to every
        value including this one.

        `sensitivity` cannot reach this: it re-runs an OP LIST under the other
        reading, and a run that filters inside a script has no ops to re-run.
        Nothing recorded a clash, so the finish gate had nothing to act on.

        Silent when the run used `match_rules` -- that op already reads an
        unset cell as unscoped, so the choice was made deliberately.
        """
        if not str(answer or "").strip():
            return ""
        if any(s.tool == "transform_data" and "match_rules" in json.dumps(s.args or {})
               for s in steps):
            return ""
        for path, open_cols, rows, frame in self._rules_tables_touched(steps):
            if self._keys_named_in(frame, answer) < self._A_SELECTION_NAMES:
                continue
            listed = ", ".join(
                f"{c} ({n} of {rows} unset)"
                for c, n in sorted(open_cols.items(), key=lambda x: -x[1])[:4]
            )
            return (
                "REFUSED. You are listing the rows that apply, and you selected "
                f"them from a RULES TABLE without match_rules.\n\n"
                f"    {path} — columns left UNSET: {listed}\n\n"
                "An empty cell there is not a value that fails your test. It "
                "means the rule is NOT SCOPED by that column, so it applies to "
                "every value of it including yours. Matching only rows that "
                "name your value drops every unscoped rule, and those belong in "
                "the answer.\n\n"
                "Re-select with transform_data op 'match_rules' and `selectors`, "
                "which reads an empty cell as a match. If the strict reading is "
                "the one you mean, say so and finish again — you will not be "
                "stopped twice."
            )
        return ""

    def _invented_formula(self, steps: list[Step], answer: str = "") -> str:
        """Refuse ONCE: a self-authored formula while its definition sits unread.

        MEASURED ON TWO MODELS, DABstep 1273. The workspace held `manual.md`,
        which states `fee = fixed_amount + rate * transaction_value / 10000`.
        Both gpt-oss-20b and gpt-oss-120b read the DATA repeatedly, never opened
        the manual, wrote `fixed_amount + rate/100 * 10` -- wrong by a factor of
        100 -- and reported the result as a finished answer. 4.91715 against a
        true 0.120132, twice, from models five times apart in size.

        SO IT IS NOT MODEL WEAKNESS, and it is not fixable by telling. An
        affordance naming both documents was rendered FIRST in the prompt on
        both runs and ignored by both. That is this project's oldest measured
        rule arriving again: harness-does-it beats telling-the-model.

        WHY THE HARNESS CANNOT JUST CHECK THE ARITHMETIC. `derive` replays, so
        the figure is filed REPLAYED_DERIVATION and certified. But replaying an
        expression you invented proves you can repeat it, never that it was the
        right expression -- and the quantity's definition is a DOMAIN fact that
        no amount of recomputation can supply. The only thing here that knows
        the formula is the document.

        NARROW ON PURPOSE. It fires only when a `derive` expression was authored
        AND a plain-text document was never opened -- both halves, or an honest
        run that derived `ratio = a / b` beside an unrelated README would be
        bounced for nothing. One bounce, shared with the other two gates, so a
        run near its ceiling is never sent back twice.
        """
        derived = [
            str(op.get("expression") or "")
            for s in steps if s.tool == "transform_data"
            for op in (s.args.get("ops") or [])
            if isinstance(op, dict) and op.get("op") == "derive" and op.get("expression")
        ]
        if not derived:
            return ""

        def _norm(p: Any) -> str:
            """The BASENAME, lowered. Not the path.

            A run names `output_path='avg_fee.txt'` and the file lands at
            `data/avg_fee.txt` -- the same mismatch `readBackAs` exists to
            paper over -- so the listing reports it at a path the step never
            recorded and a path comparison calls it unread. Two genuinely
            different documents sharing a basename would be treated as one,
            which FAILS OPEN: the gate stays quiet. For a check that costs a
            turn, quiet is the right direction to be wrong in.
            """
            return str(p or "").replace("\\", "/").rstrip("/").rsplit("/", 1)[-1].lower()

        opened = {
            _norm(s.args.get("path"))
            for s in steps if s.tool in ("read_file", "read_document")
        }
        # A FILE THIS RUN WROTE IS NOT DOCUMENTATION. `avg_fee.txt`, written by
        # the very transform under scrutiny, matched `.txt` and was never going
        # to be "read" -- so without this the gate refuses every run that saves
        # a text output, forever, which is a worse failure than the one it is
        # here to catch. Taken from the steps rather than by naming conventions:
        # the run knows what it wrote.
        opened |= {
            _norm(s.args.get(key))
            for s in steps
            for key in ("output_path", "path")
            if s.tool in ("write_file", "transform_data", "run_python", "edit_file")
            and s.args.get(key)
        }
        try:
            from app.engines.affordances import _TEXT_DOC_SUFFIXES

            listing = wt.list_files(self.project_id) or {}
        except Exception:  # pragma: no cover - an unreadable workspace
            return ""

        unread = [
            p for p in (
                str(f.get("path") or "") for f in (listing.get("files") or [])
            )
            if p.lower().endswith(_TEXT_DOC_SUFFIXES) and _norm(p) not in opened
        ]
        if not unread:
            return ""
        # Biggest first: see the note on `calls` below.
        sizes = {str(f.get("path") or ""): int(f.get("size_bytes") or 0)
                 for f in (listing.get("files") or [])}
        unread.sort(key=lambda p: -sizes.get(p, 0))

        # THE EXACT NEXT CALL, FIRST, READY TO COPY.
        #
        # An 8B model cannot be asked to work out which file to open from a
        # paragraph about denominators; a 2T model does not need the paragraph.
        # So the harness -- which already knows the answer -- does the deciding
        # and hands over one literal action. That is the whole design rule for
        # every refusal here: compute the next step, print it, explain after.
        #
        # MEASURED: the earlier prose version of this ("read_file(path) them,
        # then re-derive") was rendered FIRST in the prompt to both gpt-oss-20b
        # and gpt-oss-120b as an affordance, and both ignored it and invented a
        # formula anyway. Naming the path is the difference between an
        # instruction and a suggestion.
        # EVERY CALL, NOT THE BEST ONE. Choosing which file "probably" defines
        # the quantity would be a relevance heuristic, and a wrong guess sends
        # the model to the wrong file with the harness's authority behind it.
        # Listing them costs a step each and needs no judgement from either
        # side -- the model works down the list, and a file that says nothing
        # useful costs one read. Biggest first is the only ordering, because a
        # definition lives in the substantial document rather than the stub,
        # and it is a tiebreak rather than a claim.
        calls = "\n".join(f'    read_file(path="{p}")' for p in unread[:3])

        # NAME THE DEAD NUMBER.
        #
        # MEASURED, gpt-oss-120b: after this refusal the model DID read the
        # manual -- both halves of it -- and then finished by reporting the
        # figure it had computed BEFORE reading, from the formula that was
        # refused. It obeyed the instruction it was given ("read these") and
        # skipped the one that mattered ("compute again"). 4.917154 against a
        # true 0.120132, having just read the line that defines the formula.
        #
        # "Redo the work" is an abstraction. A specific string that must not
        # appear again is something a small model can check itself against, so
        # the figure is quoted back and declared void.
        void = ""
        figures = re.findall(r"-?\d+\.\d{3,}|-?\d{2,}", str(answer or ""))
        if figures:
            void = (f"\nThe number you just tried to report ({figures[0]}) came "
                    "from that formula. It is VOID. Do not report it again.\n")
        return (
            "REFUSED. Do these next, in order:\n\n"
            f"{calls}\n"
            "    then run your transform AGAIN, with the formula you find there\n"
            "    then finish, with the NEW number\n"
            + void + "\n"
            "WHY: you wrote this formula yourself — "
            + "; ".join(sorted(set(derived))[:2])
            + ". Those files are here and unopened, and a file like that is "
            "where a unit, a denominator, a rate convention, or a rule that "
            "counts blanks as 'applies to everything' is written down. Nothing "
            "in the numbers can tell you any of those.\n\n"
            "If none of them define it, say so in your answer and finish "
            "again. You will not be stopped a second time."
        )

    def _unmet_obligations(self) -> str:
        """Did this run file a plan and then finish without calling half of it?

        MEASURED on the live store, over every run that is not a one-step chat
        chart: **35 of 70 runs that ended `complete` were carrying UNEXPLAINED
        obligations** -- plan steps the run itself offered, never called, and
        never failed. Half. The named capabilities are ordinary and load-bearing
        (`test_hypothesis`, `screen_leakage`, `rank_signals`, `run_python`), not
        exotica the plan threw in.

        THE TRACKER ALREADY EXISTED AND THE FINISH DOOR NEVER ASKED IT.
        `run_graph.obligations` is written on every run and read by
        `api/runs.py`, `handoff` and `partial_report` -- so the fact was
        recorded, served and rendered, and the one actor who could act on it
        was the one nobody told. That is this codebase's standing defect class
        wearing its most expensive shape: not a missing engine, a missing
        reader.

        `unexplained_only=True` IS THE WHOLE RESTRAINT. `_abandonment_reason`
        has three verdicts and only one of them is the run's to answer for:
        `unreachable` is a workspace limitation and `attempted` already has a
        cause on the record. Neither is mentioned here, because a refusal that
        names something the harness knows will not work teaches the model to
        ignore refusals.

        BOUNCED ONCE, NEVER TRAPPED, and this is what makes it safe to add:
        `_finish_bounced` is a single flag for the whole run. If another
        refusal already fired this joins that one message rather than costing a
        second turn, and the next finish is accepted whatever this says. A run
        that decides a step is genuinely unnecessary must still be able to end
        -- it just has to end having been told, once, what it skipped.

        A CHECK IS NEVER WORTH THE RUN: any failure to read the graph returns
        "", the same trade every other reader of it makes.
        """
        try:
            from app.engines import run_graph as _rg

            rows = _rg.obligations(self.project_id, self.run_id,
                                   unexplained_only=True) or []
        except Exception:  # pragma: no cover - a check never fails a run
            logger.debug("could not read obligations for %s", self.run_id,
                         exc_info=True)
            return ""
        # ORDERED AND DEDUPLICATED, first occurrence wins: a plan may offer the
        # same capability twice and a reader counting them would read one
        # skipped step as two.
        named: dict[str, None] = {}
        for row in rows:
            action = str((row or {}).get("action") or "").strip()
            if action:
                named.setdefault(action, None)
        if not named:
            return ""
        which = ", ".join(list(named)[:5])
        return (
            f"PLAN STEPS THIS RUN OFFERED AND NEVER CALLED: {which}. They were "
            "not attempted and did not fail -- the plan named them and the run "
            "went past them. Either call them now, or say in your answer why "
            "the question is settled without them. Finishing is allowed either "
            "way; answering as though they were never planned is not."
        )

    @staticmethod
    def _missing_requested_deliverable(objective: str, steps: list[Step]) -> str:
        """A requested artifact must be created, not merely described.

        The same invariant covers charts, maps, tables, reports, scripts and
        files: if the user asked Labrynn to produce a durable object, a finish
        without any produced file is not complete. This is deliberately about
        the user's request and the run graph, not the model's prose, so it does
        not become a visualization-specific benchmark patch.
        """
        text = str(objective or "")
        wants_artifact = re.search(
            r"(\.(?:csv|tsv|xlsx|xls|pdf|png|svg|md|docx|pptx|json)\b|"
            r"\b(?:spreadsheet|workbook|deck|slide|slides|one.?pager|dashboard|"
            r"heatmap|chart|graph|plot|diagram|visuali[sz](?:e|ation)?)\b|"
            r"\b(?:give|send|hand|get|make|build|drop|put|export|download)\b"
            r".{0,40}\b(?:file|report|table|csv|sheet|chart|copy|artifact)\b)",
            text,
            re.I,
        )
        if not wants_artifact:
            return ""
        produced = [
            str(path)
            for step in steps
            for path in (getattr(step, "produced", None) or [])
            if str(path).strip()
        ]
        if produced:
            return ""
        return (
            "REQUESTED DELIVERABLE MISSING: the user asked for a durable output "
            "(chart, graph, map, table, report, file or similar), but no step "
            "created a file artifact. Create the requested object with a tool "
            "that records an output path, then finish. If it truly cannot be "
            "created, finish as unanswerable/partial and say exactly what input "
            "or capability is missing."
        )

    def _answer_not_self_contained(self, objective: str, answer: str) -> str:
        """A finished answer must carry the result, not only point at a file.

        Artifacts are durable evidence, but the chat answer is still the user's
        handoff. "See report.md" is not a result unless the result, caveat and
        next step are also in the answer. This gate is intentionally generic:
        it applies to any artifact-backed deliverable, not only charts.
        """
        text = str(answer or "").strip()
        if not text:
            return ""
        asks_explanation = re.search(
            r"\b(explain|result|caveat|next step|what should|summari[sz]e|"
            r"analy[sz]e|analysis|finding)\b",
            f"{objective}\n{self._workspace_context}",
            re.I,
        )
        file_only = re.fullmatch(
            r"(?is).{0,120}\b[\w./\\-]+"
            r"\.(?:md|txt|csv|tsv|xlsx|png|svg|html|json|pdf)\b.{0,120}",
            text,
        )
        if asks_explanation and file_only:
            return (
                "FINAL ANSWER IS NOT SELF-CONTAINED: the run may reference an "
                "artifact, but the answer itself must state the main result, "
                "the evidence used, a caveat, and the next step. Read the file "
                "you wrote if needed, then finish with the result in the answer."
            )
        return ""

    #: Does the contract ask which item leads and by how much?
    #:
    #: ONE RECOGNISER, TWO CALLERS, and that is the whole point of lifting it
    #: out of the gate below. The gate refuses a finish that omits a margin;
    #: the partial-door composer WRITES one. While they were separate, a
    #: question the gate did not think asked for a margin could still be
    #: answered with one -- the composer fired on the mere presence of a
    #: two-column aggregate.
    #: TWO FIXTURE NOUNS WERE IN A PRODUCTION PREDICATE. `richest` and `purest`
    #: are the superlatives of two domains this repository invented for its own
    #: regressions (a placer box; a girandole's `gilt_purity_pct`), and they
    #: were sitting in the recogniser that decides whether a USER'S question
    #: asked for a margin. Deleted, and the generic English superlatives kept:
    #: `top`, `highest` and `lowest` are how a question is phrased, the other
    #: two are how a benchmark was phrased.
    #:
    #: AND GATE 1 CANNOT SEE THIS CLASS, which is why it survived.
    #: `test_no_benchmark_vocabulary_reaches_the_model` checks what is SAID to
    #: the model; this is a predicate that DECIDES for it, and no gate reads
    #: those. A list that grows one superlative per measured domain is a record
    #: of what has been seen, not a recogniser.
    #:
    #: THE DIRECTION IS DECLARED: this can only ever recognise FEWER questions,
    #: so a question phrased with one of those two words stops being refused for
    #: a missing margin. Measured over both halves of this gate's own
    #: regressions and the two fresh domains in
    #: `test_the_prompt_supplies_no_subject_of_its_own`, every generic phrasing
    #: is still recognised. What remains unmeasured is the recogniser CLASS —
    #: "which site is best and by what margin" is caught, and some phrasing
    #: nobody here has thought of is not — and that is stated in
    #: `ledgers/BUILD_TERMINATE.md` as a refusal rather than patched with more
    #: words, because every word added to this list is another thing fitted to
    #: the last example somebody looked at.
    _ASKS_A_LEAD = re.compile(
        r"(margin|\bgap\b|\bdelta\b|\bspread\b|how (?:much|far|big)|"
        r"by what (?:margin|distance)|difference between|"
        r"\b(?:ahead|in front|on top|leads?|leading|wins?|winner|best|"
        r"highest|lowest|most|top)\b.{0,60}\b(?:by|over|than|ahead|next|"
        r"second|runner)\b|"
        r"\b(?:by|over|than|ahead of)\b.{0,40}\b(?:next|second|runner)\b)",
        re.I,
    )

    def _contract_asks_for_a_lead(self, objective: str = "") -> bool:
        """The objective, plus what the workspace said the question was.

        `_workspace_context` is read too because the triage note carries the
        user's own note file, and on an underspecified ask ("figure out what
        is useful") that note IS the contract.
        """
        obj = objective or str(getattr(self, "objective", "") or "")
        ctx = str(getattr(self, "_workspace_context", "") or "")
        return bool(self._ASKS_A_LEAD.search(obj + "\n" + ctx))

    def _missing_lead_margin(self, objective: str, answer: str) -> str:
        """If the task asks 'by how much X leads', the composed margin is required.

        Labrynn repeatedly held the top and runner-up values but did not subtract
        them. This gate does not know the domain; it only recognises the contract
        shape ("leads by how much", "margin", "gap") and refuses a finish whose
        answer has rankings but no explicit margin/gap/difference.
        """
        if not self._contract_asks_for_a_lead(objective):
            return ""
        text = str(answer or "")
        has_margin_word = re.search(r"\b(lead(?:s)? by|margin|gap|difference)\b", text, re.I)
        numbers = re.findall(r"-?\d+(?:\.\d+)?", text)
        if has_margin_word and len(numbers) >= 1:
            return ""
        return (
            "COMPOSITION MISSING: the task asks how much the leading item beats "
            "the next item. The answer ranks or summarizes values but does not "
            "state the lead/margin/gap. Compute top value minus runner-up value "
            "from the measured table, then finish with that margin explicitly."
        )

    def _unadjudicated_reproduction(self, answer: str) -> str:
        """Is this answer comparing figures to a paper with nothing adjudicating it?

        MEASURED, and it is why offering a tool is not the same as wiring one.
        `reproduce` was built, registered, named first in the documents
        affordance and reachable in the run -- and a live reproduction of Gorman
        et al. 2014 never called it. It went further than any run before it: it
        implemented the paper's own logistic classification and AICc weighting,
        the machinery five earlier runs skipped. Then it wrote its own verdicts
        in prose -- "Claimed = 146, Recomputed = 146 (Exact match)" -- which is
        the defect the protocol exists to remove, in a run that had done the
        hard part correctly. It also reported the Adelie claim as 84.2% where
        the paper states 88.64%, and as prose nothing could check that.

        So the offer is not enough, and this is the same conclusion this
        codebase has reached about every other affordance: the harness has to
        do it, not ask.

        BOUNCED ONCE, never trapped. Exactly the shape
        `blocking_adjudications` uses above: the model gets the reason and one
        turn to register what it has already measured, and a second finish is
        accepted regardless. A run that genuinely cannot express its comparison
        as claims must still be able to end.

        Returns the refusal, or "" when there is nothing to say -- which is the
        common case: a workspace with no document, or an answer that is not
        comparing anything, costs one substring scan.
        """
        if not answer:
            return ""
        try:
            from app.engines.extract import SUPPORTED_SUFFIXES

            root = wt.project_root(self.project_id)
            documents = [
                q.name for q in root.iterdir()
                if q.is_file() and q.suffix.lower() in SUPPORTED_SUFFIXES
            ]
        except Exception:  # pragma: no cover - unreadable workspace
            return ""
        if not documents:
            return ""
        lowered = answer.lower()
        hits = [w for w in self._COMPARING if w in lowered]
        if len(hits) < 2:
            # ONE of these words is ordinary prose; two is an answer doing a
            # comparison. A single threshold is a guess either way, and the
            # cost of being wrong here is one bounced turn.
            return ""
        if _reproduce.load(self.project_id).claims:
            return ""
        return (
            "REPRODUCTION (the harness, not you): this answer compares figures "
            f"against {documents[0]} and nothing adjudicated the comparison. The "
            "verdicts in it are prose you wrote about your own numbers, which is "
            "the one thing a reproduction cannot be — a previous run wrote "
            "\"EXACT MATCH\" beside 330 and 324.\n"
            "  Register what you have already measured with reproduce(claims=[...]) "
            "— for each figure: the value THE PAPER states, the paper's own method "
            "for it, and the tolerance its precision allows — then submit yours with "
            "values_path=<a file of id,value>. The harness decides each verdict, and "
            "a claim whose method the paper never states comes back "
            "`underspecified` rather than matched.\n"
            "  You have measured the numbers already; this is registering what they "
            "were measured against. If the comparison genuinely cannot be put as "
            "claims, finish again and this will not be asked twice."
        )

    # ------------------------------------------------------------------
    # The finish gate
    # ------------------------------------------------------------------
    @staticmethod
    def _unsupported_claims(gate: Any) -> list[Any]:
        """The verdicts that may NOT leave the loop as a finished answer.

        Exactly `gate.blocking` — UNGROUNDED and CONTRADICTED. Written as a
        named function rather than inlined because what is NOT here is the
        decision:

        * UNVERIFIABLE does not refuse. It is a claim this engine cannot check,
          and refusing it would demand the model prove something the harness
          has no procedure for.
        * `unresolved` does not refuse. It denies CERTIFICATION, which is a
          different and weaker statement, and it fires on ordinary declarative
          prose that names a column.
        * `vacuous` does not refuse, and this is the one that decides whether
          the product works at all. "I could not determine this from the
          available data" extracts no checkable claim, so it is vacuous, so a
          gate keyed on `certifiable` would refuse the honest answer forever
          and finish only a confident one. This gate refuses UNSUPPORTED
          claims, never modest ones.
        """
        return list(getattr(gate, "blocking", []) or [])

    @staticmethod
    def _central_unverified_claims(gate: Any, answer: str) -> list[Any]:
        """Unverifiable claims that are too central to file as finished.

        Most unverifiable prose is allowed: caveats, next steps and framing
        often cannot be checked by the grounding engine. This narrower gate is
        for claims that ARE the deliverable: "the regression was run", "the
        chart/table/file is available", "X is highest", "the p-value is
        available". If the run did not record that work, a stronger model can
        otherwise bluff past the harness by saying the work is done.
        """
        if not answer:
            return []
        verdicts = list(getattr(gate, "verdicts", []) or [])
        central = re.compile(
            r"\b("
            r"completed|available|performed|tested|regression|hypothesis|"
            r"coefficient|confidence interval|p[- ]?value|rank(?:ed|ing)?|"
            r"highest|lowest|purest|richest|lead(?:s|ing)?|"
            r"chart|plot|graph|table|file|artifact|pipeline|model"
            r")\b",
            re.I,
        )
        out: list[Any] = []
        for verdict in verdicts:
            verdict_value = str(getattr(getattr(verdict, "verdict", None), "value",
                                        getattr(verdict, "verdict", "")) or "").lower()
            text = str(getattr(getattr(verdict, "claim", None), "text",
                               getattr(verdict, "text", "")) or "")
            ref = getattr(verdict, "supporting_ref", None)
            if verdict_value == "unverifiable" and not ref and central.search(text):
                out.append(verdict)
        return out

    def _central_unverified_refusal(self, verdicts: list[Any], answer: str = "") -> str:
        snippets = []
        for verdict in verdicts[:8]:
            claim = getattr(verdict, "claim", None)
            text = str(getattr(claim, "text", getattr(verdict, "text", "")) or "")
            reason = str(getattr(verdict, "reason", "") or "")
            snippets.append(f"  • {text}: {reason}")
        return (
            "FINISH REFUSED by the evidence gate. The answer contains central "
            "deliverable claims that no recorded step verifies.\n\n"
            + "\n".join(snippets)
            + "\n\nCentral claims include things like a test/regression was run, a ranking "
            "was established, a chart/table/file exists, or a specific item leads. "
            "Run the tool that creates or measures it, cite that observation with "
            "finish_with_claims, or answer as a partial/unanswerable result without "
            "claiming the missing work happened."
        )

    @staticmethod
    def _unsupported_detail(unsupported: list[Any]) -> str:
        """One line naming what was not supported — for the stop explanation."""
        return "unsupported: " + "; ".join(
            f"{v.claim.text!r} ({v.verdict.value})" for v in unsupported
        )

    @staticmethod
    def _quote_span(answer: str, claim: Any, window: int = 110) -> str:
        """The offending text IN ITS SENTENCE, with the span marked.

        MEASURED, alpha task 05A. A 6,500-character report with 153 grounded
        figures was filed as UNCERTIFIED — the whole run reported as failed —
        because of ONE ungrounded claim: the word "affected". The refusal named
        the word and not its location, so the model had to find one common verb
        somewhere in its own long answer and guess which use was meant. It
        failed three times and the run died.

        The span was on the claim the entire time. Quoting it turns a rewrite
        of the whole answer into a one-word edit, which is what the fix
        actually is.
        """
        span = getattr(claim, "span", None)
        text = getattr(claim, "text", "")
        if not answer or not isinstance(span, (tuple, list)) or len(span) != 2:
            return repr(text)
        start, end = int(span[0]), int(span[1])
        if not (0 <= start < end <= len(answer)):
            return repr(text)
        # Sentence bounds, so the quote reads as prose rather than a slice cut
        # through the middle of a word.
        left = max(0, answer.rfind(".", 0, start) + 1, start - window)
        right = min(len(answer), max(answer.find(".", end) + 1 or len(answer), end))
        right = min(right, end + window)
        lead = "…" if left > 0 else ""
        tail = "…" if right < len(answer) else ""
        return (f"{lead}{answer[left:start].lstrip()}>>>{answer[start:end]}<<<"
                f"{answer[end:right].rstrip()}{tail}")

    def _grounding_standing(self) -> str:
        """Where this run actually stands, READ from the ledger, not inferred.

        The refusal used to hand the model a conditional — "if no tool that
        grounds has returned anything yet, measure before you answer" — about a
        fact the harness holds and the model has to reconstruct from its own
        scrollback. MEASURED, DABstep dev 2697: 33 `run_python` steps, a ledger
        of two items, and the run resolved that conditional by abstaining.

        Stated, it settles the choice between the exits below in the one case
        where there is no choice: a run that has grounded nothing is filed
        UNGROUNDED whatever it answers, so abstention buys it nothing either.
        """
        try:
            grounded = self.ledger.has_grounding
            figures = len(self.ledger.measured_numbers())
            observations = len(self.ledger.items)
        except Exception:  # pragma: no cover - a refusal may not raise
            logger.debug("could not read ledger standing", exc_info=True)
            return ""
        if not grounded:
            return (
                "WHERE THIS RUN STANDS: nothing has entered the evidence ledger yet, so "
                "EVERY figure you write will be refused here — and a run that grounded "
                "nothing is filed UNGROUNDED whatever its answer says, modest or not. "
                "Abstaining does not change that; measuring or dropping the claim does."
            )
        return (
            f"WHERE THIS RUN STANDS: {observations} observation(s) in the ledger holding "
            f"{figures} measured figure(s) — the claim(s) above are not among them."
        )

    def _gate_refusal(self, unsupported: list[Any], answer: str = "") -> str:
        """What the model is told when `finish` is refused, and what to do.

        A refusal that does not say what to do is a dead end, and this is the
        one refusal nobody is watching — it arrives mid-run, unattended, and the
        agent has to act on it alone. So it names each span, why it failed, and
        the three moves that resolve it, one of which is always available.

        The tool list is READ from `_GROUNDING_TOOLS`, never typed out. A
        hand-copied second list is how the model comes to be told about a tool
        that stopped grounding, or not told about one that started.

        THE ASYMMETRY THIS MESSAGE HAS TO SURVIVE. Exit 1 costs steps and can
        fail; exit 3 costs one sentence and is always accepted, because an
        abstention makes no checkable claim and this gate only refuses claims.
        That is a gradient toward abstaining, and MEASURED, DABstep dev 2697, it
        ran downhill: refused once, then "Not Applicable" to a question whose
        answer is "E:13.57".

        The fix is NOT friction on exit 3 — an abstention the harness argued the
        model out of is a confident guess, which is the failure this whole file
        exists to prevent. It is to stop exit 1 being the vague one. Three things
        this refusal knew and did not say now go in it: the ROUTE for the kind of
        claim that failed (`_CLAIM_ROUTES`, not a list of every tool), what this
        run has ALREADY grounded, and — when it has grounded nothing — the fact
        that abstaining does not save it either, since such a run is filed
        UNGROUNDED whatever its answer says. That last one is information, not
        friction: it is the model choosing between two exits under a fact it was
        previously left to infer.
        """
        lines = [
            "FINISH REFUSED by the evidence gate (the harness, not you). Your answer "
            f"contains {len(unsupported)} claim(s) that nothing this run measured supports:",
        ]
        for v in unsupported:
            # The span, marked >>>like this<<<, not just the word. See
            # `_quote_span`: naming a common verb without its location made one
            # run rewrite its whole answer three times and then fail.
            lines.append(
                f"  • {v.verdict.value}: {v.reason}\n"
                f"    HERE: {self._quote_span(answer, v.claim)}"
            )
        # WHAT WOULD GROUND THESE PARTICULAR CLAIMS — before the exits, because
        # an exit list read without it is a choice between one vague option and
        # two cheap ones.
        #
        # May be EMPTY, and then nothing is printed. A kind with no producer in
        # this harness (causal, universal) has no route, and its judge's own
        # reason — already listed above with the span — carries the edit that
        # does resolve it. A route line invented to fill the gap would send the
        # model back through this same refusal; see `_CLAIM_ROUTES`.
        routes = grounded_routes_for(v.claim for v in unsupported)
        if routes:
            lines.append(
                "WHAT WOULD MAKE "
                + ("THIS CLAIM" if len(unsupported) == 1 else "THESE CLAIMS")
                + " CITABLE IN THIS RUN:\n"
                + "\n".join(f"  → {r}" for r in routes)
            )
        standing = self._grounding_standing()
        if standing:
            lines.append(standing)
        # "by the route above" ONLY WHEN THERE IS ONE. A refusal whose claims
        # are all causal/universal prints no route block, and pointing at a
        # route that is not there is the incoherence this whole pass exists to
        # remove — the model reads it, scrolls up, finds nothing, and takes the
        # exit that needs no reading.
        lines.append(
            "WHAT TO DO — pick one per claim, then call finish again:\n"
            + ("  1. MEASURE it, by the route above. Run one of: " if routes else
               "  1. MEASURE what it rests on. Run one of: ")
            + grounding_tool_list()
            + " — and cite the figure it returns, exactly as it returned it. A number you "
            "printed from your own script is your word, not a measurement, unless you emit "
            "a <<<LABRYNN_RESULT>>> block the harness re-derives.\n"
            "  2. DELETE the claim. If nothing here measured it, it is not a result of "
            "this run and the answer is better without it.\n"
            "  3. SAY SO. 'I could not determine X from the available data' is a correct "
            "answer and this gate does not refuse it — it refuses unsupported claims, not "
            "modest ones. Choose it because the data cannot answer the question, not "
            "because option 1 looks like work: an abstention on an answerable question is "
            "a wrong answer that reads as an honest one, and it is the failure this gate "
            "is most likely to cause."
        )
        # KEEP THE REST. MEASURED, FIELD_09 `run-01369313`: the answer shrank
        # 3402 -> 2393 -> 1549 -> 1007 characters across four refusals, and the
        # one attempt carrying the correct per-group means was the LAST,
        # refused at "Revisions left: 0". The three exits above are each about
        # ONE claim and none of them says the rest of the answer survives, so
        # the model rewrote shorter every time and the table the run had
        # already computed left with the prose. The user was handed a sentence
        # ending in a colon.
        #
        # THE REFUSAL PATH DROPS NOTHING; THIS MESSAGE TAUGHT IT TO. That is
        # why the fix is here and not in the gate: the gate named one claim and
        # the model heard "write less".
        lines.append(
            "KEEP THE REST. Only the claim(s) named above are refused. Every "
            "figure, table and <<<LABRYNN_RESULT>>> block in the answer you "
            "just wrote is unaffected — re-send that same answer with those "
            "claim(s) measured, scoped or deleted. A shorter answer is not a "
            "safer one, and an answer that drops a result it already measured "
            "is a worse answer than the one this gate refused."
        )
        # The count is stated because the bound is real: an answer that cannot
        # get past this gate is reported to the user as UNCERTIFIED, never as
        # complete, and the model should spend its remaining attempts knowing
        # how many there are.
        lines.append(
            f"Revisions left before this run is reported UNCERTIFIED: "
            f"{max(0, MAX_GATE_REFUSALS - self._gate_refusals)}."
        )
        return "\n".join(lines)

    # ------------------------------------------------------------------
    def _resolved_dataset_path(self) -> Optional[str]:
        """This run's dataset as an ABSOLUTE path, for readers outside the loop.

        Inside the loop a dataset is workspace-relative, because that is what
        every tool takes and what keeps an absolute path off the wire. A module
        that only reads the file — `verification_engine` — has no project in
        scope and cannot do that resolution itself, so it must be handed one
        that already resolves.

        Returns None when there is no dataset or the path escapes the
        workspace: the caller's contract already treats None as "this channel
        is unavailable", which is the honest answer, and a path that fails
        containment must never be opened just because a verifier asked.
        """
        raw = self.dataset_path
        if not raw:
            return None
        # ALREADY ABSOLUTE: pass it through untouched.
        #
        # `resolve_in_project` is containment for paths the MODEL supplies, and
        # it refuses anything outside the workspace — correctly. But
        # `dataset_path` is supplied by the CALLER, and a caller that already
        # holds an absolute path (every test fixture, and any embedding that
        # points the loop at a file it owns) would have that path refused and
        # the verification channel silently switched off. Which is the exact
        # failure this method was added to fix, reintroduced from the other
        # side: it returned None, and None means "channel unavailable".
        if os.path.isabs(raw):
            return raw
        try:
            return str(wt.resolve_in_project(self.project_id, raw))
        except Exception:
            logger.debug("could not resolve %r in %s", raw, self.project_id, exc_info=True)
            return None

    # ------------------------------------------------------------------
    def _save_trained_models(
        self,
        out: dict[str, Any],
        *,
        decision: Any = None,
        step_index: Optional[int] = None,
    ) -> None:
        """Persist the tournament's rows so a trained model outlives the run.

        Before this, the agent hand-wrote sklearn in run_python, printed real
        ROC-AUCs, and persisted NOTHING — the run's own report claimed
        cross-validated modelling while the models table stayed empty.

        `decision` is the consent gate's answer for THIS training call, taken a
        few lines above the call site. It used to be used to branch and then
        dropped, so nothing in the store ever linked a model back to the request
        that caused it — see `provenance`. Passing it here rather than
        re-deriving it keeps one decision per artifact: a second `consent.gate`
        call at save time could answer differently from the one that authorised
        the work, and the artifact would then carry a provenance its own
        creation contradicts.
        """
        from app import store
        from app.engines import provenance

        rows = out.get("models") or []
        if not rows:
            return
        for row in rows:
            if isinstance(row, dict):
                provenance.stamp(
                    row, step=step_index, run_id=self.run_id,
                    decision=decision, tool="train_model",
                )
        try:
            store.save_models(self.run_id, self.project_id, rows)
        except Exception:
            # models.run_id is a foreign key. A loop constructed without the
            # caller's run id (or driven outside the API) has no run row yet, and
            # losing a real trained model to a bookkeeping row would be absurd —
            # so the row is created and the write retried, once.
            try:
                store.create_run(self.run_id, self.project_id, "agent loop")
                store.save_models(self.run_id, self.project_id, rows)
            except Exception:
                logger.warning(
                    "could not persist trained models for %s", self.project_id, exc_info=True
                )

    # ------------------------------------------------------------------
    def _replayable_steps(self, result: LoopResult) -> int:
        """How many steps of this run a pipeline could actually replay.

        Read from `pipeline_engine._TOOL_TO_CAPABILITY`, the table promotion
        itself walks, so an offer here cannot promise a pipeline that promotion
        would then refuse to build — and a tool added to that table starts
        counting here without anybody remembering to come back.
        """
        try:
            from app.engines.pipeline_engine import _TOOL_TO_CAPABILITY
        except Exception:  # pragma: no cover - defensive; this must not kill a run
            return 0
        return sum(1 for s in result.steps if s.ok and s.tool in _TOOL_TO_CAPABILITY)

    def _settle_pipeline(self, result: LoopResult, objective: str) -> None:
        """Save a pipeline only if the user asked; otherwise SAY it could be.

        Nothing that persists as an artifact — a dataset, a model, a pipeline —
        may be created because a run felt like it. MEASURED on the live store:
        30 of the 31 pipelines were auto-promoted from finished runs and
        exactly ONE was designed by a user; they are named after run objectives
        ('profile a large csv'), so the shelf meant to deliver "design once, run
        repeatedly" is full of near-duplicate junk. Hypotheses, tests and
        testing itself stay fully autonomous — those are how the agent works,
        not things it leaves behind for someone to find.

        `consent.gate` is the decision, not a second rule written here: it
        already distinguishes "they did not ask" from "nothing read this turn",
        and it carries the SENTENCE that offers the artefact, because a refusal
        the user cannot act on is worse than the artefact it prevented. With no
        `understanding` in hand it answers UNREADABLE, which offers and does not
        grant — so the default is not to promote, and it is the module's
        default rather than a duplicate of it living here.

        `save_pipeline=True` is a caller asserting it already holds the user's
        ask from a channel this loop cannot see. It is not the normal path and
        nothing in the API passes it.
        """
        from app.engines import consent
        from app.engines.resources import KIND_PIPELINE

        replayable = self._replayable_steps(result)
        if not replayable:
            # Do not offer what cannot be built (house rule 6). This is not a
            # consent question at all: there is nothing here to keep.
            result.pipeline_note = (
                "Nothing in this run is re-runnable unattended: no step of it maps to a "
                "pipeline capability, so there is no pipeline to save."
            )
            return

        decision = consent.gate(
            KIND_PIPELINE, self.understanding,
            # Point the offer at something real rather than at a category.
            subject=(
                f"the {replayable} re-runnable step(s) of this run are here in the "
                "conversation"
            ),
        )
        if self.save_pipeline or decision.granted:
            # The gate's answer is CARRIED, not just branched on. It was
            # computed for every promotion and discarded, so nothing in the
            # store could tell a pipeline the user asked for from one a run
            # built on its own initiative -- the distinction this gate exists
            # to draw, thrown away the instant it was drawn.
            self._promote_to_pipeline(result, objective, decision=decision)
            return
        # No unsolicited pipeline CTA. A pipeline is a persistence artifact, not
        # a generic follow-up suggestion; surfacing it after every merely
        # replayable run made failed/unfinished investigations feel like product
        # spam. If the user asks to save/design one, the granted branch above
        # still handles it.
        result.pipeline_note = None

    def _promote_to_pipeline(
        self, result: LoopResult, objective: str, *, decision: Any = None
    ) -> None:
        """Turn a finished investigation into something re-runnable, ON REQUEST.

        This is the product promise: design it once, run it repeatedly. It used
        to happen automatically to every completed run, on the argument that the
        user should get the pipeline because the investigation succeeded. See
        `_consent_to_persist` for what that produced and why the caller now has
        to ask.
        """
        from app.engines.pipeline_engine import PipelineEngine, PipelineError

        # Steps promotion could not make repeatable. Saying "saved as a
        # re-runnable pipeline" while quietly leaving out the step that computed
        # the answer is the one thing a promotion note must never do.
        dropped: list[str] = []
        try:
            result.pipeline_id = PipelineEngine.from_agent_steps(
                self.project_id,
                objective[:120] or "investigation",
                # The FULL arguments, not step.to_dict() — that clips a long
                # string arg at `_ARG_CEILING`, and a pipeline saved from
                # truncated source is a pipeline of syntax errors.
                #
                # THIS BYPASS WAS THE WHOLE DIAGNOSIS. It was written when the
                # clip was 400 characters, i.e. shorter than most real scripts,
                # and it fixed the problem for ONE reader while the persisted
                # row, `handoff`, `run_ledger`, `partial_report` and replay
                # kept the 400. The clip is now 4,000, so the bypass is belt
                # and braces rather than the only copy — and it stays, because
                # a promoted pipeline is the one artifact that must be exact at
                # any ceiling.
                # `produced` travels with the step. Promotion works out a
                # step's outputs from its ARGUMENTS, which cannot work for a
                # tool that names its own output -- so every later step that
                # read one of those files looked like a stale read and was
                # dropped. See `Step.produced`.
                [{"tool": s.tool, "args": s.args, "ok": s.ok, "thought": s.thought,
                  "produced": list(s.produced)}
                 for s in result.steps],
                dataset_path=self.dataset_path,
                run_id=self.run_id,
                skipped_out=dropped,
                # `save_pipeline=True` reaches here with decision=None -- a
                # caller asserting the user's ask from a channel this loop
                # cannot see. The stamp then records WHEN and by WHAT and
                # leaves `userAsked` unset, which is the honest answer: consent
                # was given somewhere this loop did not witness.
                provenance=provenance.stamp(
                    {}, step=len(result.steps), run_id=self.run_id,
                    decision=decision, tool="promote_to_pipeline",
                )["provenance"],
            )
            result.pipeline_note = "saved as a re-runnable pipeline" + (
                f" — but {len(dropped)} step(s) could not be made repeatable and were left out, "
                f"so it reproduces less than this run did. First reason: {dropped[0]}"
                if dropped else ""
            )
        except PipelineError as e:
            # Not every investigation has a replayable spine (a run that only
            # read files, or one whose steps cannot be re-pointed at new data).
            # Say why rather than leaving an empty panel to be interpreted.
            result.pipeline_note = str(e)
        except Exception:  # pragma: no cover - promotion must never kill a run
            logger.exception("pipeline promotion failed for %s", self.project_id)
            result.pipeline_note = "pipeline promotion failed; see the server log"

    # ------------------------------------------------------------------
    # Plan adherence
    # ------------------------------------------------------------------
    def _mark_plan_step(self, tool: str, step_index: int) -> None:
        """Tick off the first pending plan step this tool satisfies."""
        for ps in self.plan_steps:
            if ps["action"] == tool and ps["executed_at_step"] is None:
                ps["executed_at_step"] = step_index
                return

    def _route(self, reachable: Iterable[str],
               steps: list[Step]) -> Optional[dict[str, Any]]:
        """The best next capability from state, or None. NO MODEL, NO PROSE.

        THE ONE SOURCE IS THE PLAN, and that is a refusal rather than a
        shortcut. `planner.PLAN_SCHEMA` declares `steps[].action` with
        `"enum": list(PLANNABLE)`, filled in a separate schema-constrained call
        and matched against execution by id in `_mark_plan_step`. It is the
        only forward selection in this system that is a closed vocabulary
        rather than a phrasing, and BUILD_OBLIGATION Part II is the measurement
        of what happens to anything derived from the other kind: a
        word-boundary scan of the tool enum over a real answer returns 18
        selections where there was 1, and 8 of the 18 sit under the run's own
        heading "Unavailable / blocked paths". A router with a second,
        prose-derived source would route a run at the capabilities it had just
        correctly declined.

        Three exclusions, each a fact the process already holds:

        ``not reachable``  computed INSIDE the turn, against the set the prompt
                           and the wire schema were built from. `_ever_reachable`
                           is the union over the run and is right for the
                           post-mortem verdict; it is wrong here, because a tool
                           offered at step 0 and gone by step 9 is not a route
                           at step 9.
        ``already failed`` a tool that failed in this run is owned by
                           `recovery`, which has the attempt, the error class
                           and the refusal. Routing at it again is the second
                           opinion this codebase's last four defects were made
                           of.
        ``already passed`` MEASURED, 85 runs / 301 turns in the run-graph
                           corpus: re-offering a route the model went past once
                           drops the hit rate from 50.3% to 42.9% and leaves 99
                           abandonments unexplained instead of 75. The router's
                           opinion is worth exactly one turn. This is not a
                           tuned patience value -- 2 and 3 were measured too and
                           both are worse than 1 on every axis.

        Returns the plan's own row, so nothing downstream re-derives the step
        number or the purpose from the action name.
        """
        reachable = set(reachable)
        failed = {s.tool for s in steps if not s.ok}
        if not self.plan_steps:
            return self._bootstrap_route(reachable, failed)
        for ps in self.plan_steps:
            action = ps["action"]
            if ps["executed_at_step"] is not None:
                continue
            if action in failed or action in self._route_passed:
                continue
            if action not in reachable:
                continue
            return {
                "action": action,
                "source": "plan",
                "planStep": ps["index"] + 1,
                "purpose": ps["purpose"],
            }
        return None

    def _bootstrap_route(self, reachable: set[str],
                         failed: set[str]) -> Optional[dict[str, Any]]:
        """The route for a run that filed no plan. STILL ADVISORY, STILL ONE SOURCE.

        `_route` used to return None the moment `plan_steps` was empty, so on a
        planless run the router was not wrong, it was OFF -- and everything
        downstream went off with it: the STILL-OPEN line after a failed call,
        the departure record, and `routeLog`, which came back empty for a
        structural reason that reads exactly like "the harness considered this
        run and had nowhere to send it". Those are different facts and a reader
        could not tell them apart.

        THE STATE GOAL IS NOT DERIVED HERE, IT IS READ. `ledger.has_grounding`
        and the narrowing in `_next_action` already express it: a run that has
        admitted no grounded evidence has exactly one thing it must do, and the
        prompt and the wire schema are already narrowed to the set that does it.
        This reports the same judgement rather than making a second one. Once
        `has_grounding` is true there is no plan to sequence against, so there
        is nothing honest left to say and it returns None -- the bootstrap
        cannot propose an analysis, only the precondition for having one.

        THE OBJECTIVE AND THE WORKSPACE ARE ALREADY IN `reachable`.
        `reachable_tools(..., dataset_path=..., affordance_block=...,
        objective=...)` consumed both one call above `_route`. Re-reading the
        objective here would be a second opinion about the same workspace, and
        the ORDER is `_GROUNDING_TOOLS`'s own, not a new list: profiling before
        testing is already written down there, and a fourth spelling of "what to
        do first" is the drift this file has paid for repeatedly.

        IT INHERITS AN ARITHMETIC AND DOES NOT CHANGE IT. The plan route is
        right 42.9% of the time on 212 of 301 measured turns, and constraining
        would have overruled the run on 57.1%. Nothing here is more accurate
        than that by assertion: `source` is `"bootstrap"` so a later measurement
        can separate the two populations, and until that measurement exists this
        binds nothing -- no enum narrowed, no call blocked, no finish withheld.
        `planStep` is None because there is no plan; every reader of that field
        must cope with its absence rather than print "planned step None".
        """
        if self.ledger.has_grounding:
            return None
        for action in _GROUNDING_TOOLS:
            if action not in _LOCAL_GROUNDING or action not in reachable:
                continue
            # The same two exclusions the plan route makes, for the same two
            # measured reasons: a tool that failed belongs to `recovery`, and
            # the router's opinion is worth exactly one turn.
            if action in failed or action in self._route_passed:
                continue
            return {
                "action": action,
                "source": "bootstrap",
                "planStep": None,
                "purpose": ("This run filed no plan and has admitted no grounded "
                            f"evidence yet; {action} is reachable now and produces "
                            f"{_GROUNDING_TOOLS[action].value} evidence."),
            }
        return None

    def _note_route_departure(self, tool: str) -> None:
        """The model was offered a route and took something else. RECORDED ONLY.

        NOT A BLOCK, AND THE MEASUREMENT IS THE REASON. On the 85-run
        run-graph corpus the routed capability is not the tool the run calls
        next on 49.7% of the turns a route is live, so a router that narrowed
        the enum to its own choice would have overruled the run on half the
        turns it fired -- and this project has already shipped a circuit
        breaker that blocked a CORRECT call and turned a recoverable argument
        bug into permanent loss of a tool. What a departure buys is a REASON:
        `_abandonment_reason` can now say a capability was offered and passed
        over, which is a decision, rather than "never executed", which is an
        accusation with no author.

        `finish` counts. A run that chose to stop while a planned capability
        was live in front of it has passed it over, and that is exactly the
        case the report was least able to describe.
        """
        route = self.route
        if not route or tool == route["action"]:
            return
        entry = self._route_passed.setdefault(route["action"], {
            "action": route["action"],
            "planStep": route["planStep"],
            "turns": 0,
            "taken": [],
        })
        entry["turns"] += 1
        if tool not in entry["taken"]:
            entry["taken"].append(tool)

    def plan_progress(self) -> str:
        """The plan with each step marked done or pending, for the prompt."""
        lines = []
        for ps in self.plan_steps:
            done = ps["executed_at_step"]
            mark = f"[done @ step {done}]" if done is not None else "[PENDING]"
            lines.append(
                f"  {ps['index'] + 1}. {mark} {ps['action']} — {ps['purpose']}"
                + (f"  ({ps['detail']})" if ps["detail"] else "")
            )
        return "\n".join(lines)

    def _abandonment_reason(self, ps: dict[str, Any],
                            steps: list[Step]) -> dict[str, str]:
        """WHY a planned capability did not run, from facts, not from prose.

        Four outcomes, and only one of them is an accusation:

        ``unreachable``  the harness never offered this tool on any turn of
                         this run, so the model had no route to it. Reporting
                         that as an abandonment blames the run for a
                         workspace limitation.
        ``attempted``    a step called it and the call failed. The obligation
                         is discharged as a refusal with a cause -- the error
                         class -- and the run is not hiding anything.
        ``declined``     the ROUTER offered it on a turn -- reachable then,
                         not merely reachable sometime -- and the model took
                         another tool and never came back. A decision with a
                         turn count and what was taken instead, not a silence.
        ``unexplained``  it was offered at some point, it was never routed to
                         and never called, and nothing failed. The honest
                         residue: on the 85-run corpus the router splits the 96
                         old `unexplained` rows into 77 `declined` and 75
                         still-unexplained (the totals differ because the router
                         also retires a route after one departure, which changes
                         which later steps ever become live).

        NOT INFERRED FROM TEXT. No answer, no `thought` and no observation is
        read here. Measured on the trace that motivated this: scanning the
        run's own answer for members of the tool enum returns 18 names where
        one capability was selected, and 8 of the 18 appear only under a
        heading the run wrote as "Unavailable / blocked paths" -- so a
        text-derived obligation accuses a run of abandoning precisely the
        capabilities it correctly declined. See BUILD_OBLIGATION.md Part II.
        """
        action = ps["action"]
        n = ps["index"] + 1
        # `_ever_reachable` is empty only when no turn built a prompt (a run
        # that never called the model). Unknown is not unreachable, so the
        # emptiness case falls through to the ordinary verdicts.
        if self._ever_reachable and action not in self._ever_reachable:
            return {
                "reason": "unreachable",
                "detail": (
                    f"Planned step {n} ({action}) never ran because this workspace "
                    f"never offered '{action}' on any turn. The plan proposed a route "
                    f"the harness could not open, so this is a limitation of the run's "
                    f"inputs and not something the run skipped."
                ),
            }
        failures = [s for s in steps if s.tool == action and not s.ok]
        if failures:
            classes = sorted({s.error_class or "error" for s in failures})
            return {
                "reason": "attempted",
                "detail": (
                    f"Planned step {n} ({action}) was attempted {len(failures)} time(s) "
                    f"and did not complete ({', '.join(classes)}). The conclusions rest "
                    f"on less than the plan proposed, with a cause on the record."
                ),
            }
        passed = self._route_passed.get(action)
        if passed:
            return {
                "reason": "declined",
                "detail": (
                    f"Planned step {n} ({action}) was available and the harness "
                    f"routed to it on {passed['turns']} turn(s); the run chose "
                    f"{', '.join(passed['taken'])} instead and never came back. "
                    "The conclusions rest on less than the plan proposed, and the "
                    "run went past this deliberately rather than never reaching it."
                ),
            }
        return {
            "reason": "unexplained",
            # Byte-identical to the sentence this report has always produced:
            # the reader of an unexplained abandonment learns nothing new, and
            # everything downstream that matched on it keeps matching.
            "detail": (
                f"Planned step {n} ({action}) was never executed. "
                "The conclusions therefore rest on less than the plan proposed."
            ),
        }

    def divergence_report(self, steps: list[Step]) -> list[dict[str, Any]]:
        """Where execution departed from the plan.

        Reported, never reconciled. Rewriting the plan to match what happened
        would make every run look perfectly pre-registered, which is precisely
        the claim a pre-registration is supposed to be able to fail.
        """
        if self.plan is None:
            return []
        out: list[dict[str, Any]] = [
            {
                "kind": "abandoned",
                "planStep": ps["index"] + 1,
                "action": ps["action"],
                "purpose": ps["purpose"],
                **self._abandonment_reason(ps, steps),
            }
            for ps in self.plan_steps
            if ps["executed_at_step"] is None
        ]
        planned_actions = {ps["action"] for ps in self.plan_steps}
        for tool in dict.fromkeys(s.tool for s in steps if s.ok):
            # File and read tools are the mechanics of any step; only the
            # measuring tools change what was tested.
            if tool in _GROUNDING_TOOLS and tool not in planned_actions:
                out.append({
                    "kind": "unplanned",
                    "planStep": None,
                    "action": tool,
                    "purpose": "",
                    # Every entry carries `reason`, so a consumer reads one key
                    # rather than branching on `kind` to know whether it may.
                    "reason": "unplanned",
                    "detail": (
                        f"'{tool}' produced evidence but appears in no plan step, so its "
                        "results were not pre-registered."
                    ),
                })
        return out

    def _multiplicity_standing(self) -> str:
        """Where this run stands on multiple comparisons, as at this turn.

        THE GAP THIS CLOSES, measured on alpha 10B. The per-step NOTE fires
        whenever `run_python` contains a statistical call, and the AGGREGATE —
        "at least N further tests ran outside this denominator, so the
        false-discovery rate is UNDERSTATED" — is assembled only while
        reporting another `test_hypothesis`. 10B ran one hypothesis test and
        then three scripts, so the aggregate was never built, and the run wrote
        its answer with thirteen uncounted tests behind it and nothing in front
        of it saying so.

        Returned as a standing block rather than an event, because the turn
        that needs it is the one where the answer gets written, and that turn
        may be many steps after the last test. Empty until there is something
        true to say — a run with one test and no scripts sees nothing.
        """
        counted = len(self.tests_run)
        uncounted = sum(int(u.get("detected_call_sites") or 0)
                        for u in self.uncounted_tests)
        if not counted and not uncounted:
            return ""
        lines = [f"MULTIPLE COMPARISONS: {counted} p-value(s) in this run's "
                 f"correction denominator."]
        if uncounted:
            lines.append(
                f"  At least {uncounted} further test(s) ran OUTSIDE it, in "
                "scripts whose p-values are not machine-readable. The "
                "false-discovery rate is therefore UNDERSTATED."
            )
            lines.append(
                "  If your answer reports anything as significant, say that the "
                "correction is incomplete and how many tests it omits. Reporting "
                "an adjusted p-value while ignoring most of the tests is worse "
                "than reporting none."
            )
        return "\n".join(lines)

    def pre_registration_report(self) -> list[dict[str, Any]]:
        """Every registration, with the ordering that decides whether it counts."""
        out = []
        for key, r in self.registered.items():
            # Read the index the verdict was actually decided against, not a
            # fresh lookup: they disagree for any registration without a feature.
            first = r.get("first_tested_at_step")
            if first is None and r.get("feature"):
                first = self.first_test_step.get(r["feature"])
            out.append({
                "key": key,
                "hypothesis": r.get("hypothesis"),
                "falsifier": r.get("falsifier"),
                "feature": r.get("feature") or "",
                "source": r.get("source", "model"),
                "registeredAtStep": r.get("registered_at_step"),
                "firstTestedAtStep": first,
                "tested": bool(r.get("tested")),
                # None means "never tested", which is neither a pass nor a fail.
                "preRegistered": r.get("pre_registered"),
                "matchedBy": r.get("matched_by"),
                # The judgement, not just the ordering. `preRegistered` only ever
                # said "this was written down before it was tested"; `verdict`
                # says whether the prediction held, was refuted, or was answered
                # by a test that could not evaluate it at all.
                "verdict": r.get("verdict"),
                "structured": (
                    r["structured"].to_dict() if r.get("structured") is not None else None
                ),
            })
        return out

    def _count_ranked_associations(
        self, signals: list[dict[str, Any]], target: str, step_index: int
    ) -> str:
        """Put rank_signals' comparisons into the denominator where possible.

        One rank_signals call measures k associations. Every one of them is a
        chance to see a spurious effect, and the model then picks the top of
        that list to test — so leaving all k out of the denominator understates
        the false-discovery rate by exactly the amount that matters most.

        For the numeric signals the p-value is not estimated, it is DERIVED:
        rank_signals reports |pearson r| and n, and the two-sided p of a Pearson
        r is a closed-form function of (r, n) via t = r*sqrt(n-2)/sqrt(1-r^2).
        Same statistic, same data, no new assumption.

        Categorical signals are scored by group-mean spread over sd, which is
        not a test statistic with a null distribution, so no p-value exists for
        them. They are reported as uncounted rather than assigned a number.
        """
        from scipy import stats as _st

        counted, uncountable = 0, 0
        for s in signals:
            r, n = s.get("effect_size"), s.get("n")
            if s.get("kind") == "numeric" and isinstance(r, (int, float)) and isinstance(n, int) and n > 2:
                r = min(abs(float(r)), 0.999999)
                t = r * ((n - 2) ** 0.5) / ((1 - r * r) ** 0.5)
                p = float(2 * _st.t.sf(abs(t), n - 2))
                self.tests_run.append({
                    "feature": s.get("feature"), "target": target, "p_value": p,
                    "source": "rank_signals",
                })
                counted += 1
            else:
                uncountable += 1

        if uncountable:
            self.uncounted_tests.append({
                "source": "rank_signals",
                "step": step_index,
                "detected_call_sites": uncountable,
                "counted_in_denominator": False,
                "detail": (
                    f"{uncountable} categorical signal(s) were scored by group-mean spread, "
                    "which has no null distribution here, so no p-value exists to correct."
                ),
            })
        parts = []
        if counted:
            parts.append(
                f"{counted} numeric association(s) added to this run's multiple-comparisons "
                "denominator (two-sided Pearson p derived from the reported r and n)"
            )
        if uncountable:
            parts.append(
                f"{uncountable} categorical signal(s) NOT added: their score is a spread ratio, "
                "not a test statistic, so no p-value exists to correct"
            )
        return ("\n\nMULTIPLICITY: " + "; ".join(parts) + ".") if parts else ""

    #: Figures and column names carried on the citable-facts block. Bounded
    #: because this rides on EVERY turn: a profile of a wide file can put ~150
    #: numbers in the ledger, and restating all of them would cost more than the
    #: observation they came from.
    _CITABLE_FIGURES = 40
    _CITABLE_COLUMNS = 40

    def _citable_facts(self) -> str:
        """The operands an answer may use, read off the ledger that judges it.

        ONE SOURCE. These are not a summary written beside the evidence, they
        are `EvidenceLedger`'s own accessors -- the same ones
        `AntiHallucinationEngine.check` consults. A second list of "what was
        measured" would drift from the gate and the model would be shown facts
        the gate then refused.

        `measured_numbers` rather than `numbers`, deliberately: the latter is
        every figure in the grounding text including a profile's raw sample
        values, ~150 arbitrary numbers, which would read as a licence to cite
        any of them.
        """
        led = getattr(self, "ledger", None)
        if led is None or not getattr(led, "has_grounding", False):
            return ""
        try:
            figures = list(led.measured_numbers())[: self._CITABLE_FIGURES]
            columns = sorted(led.known_columns())[: self._CITABLE_COLUMNS]
        except Exception:  # pragma: no cover - a prompt block is never fatal
            return ""
        if not figures and not columns:
            return ""
        lines = ["MEASURED SO FAR — the only figures and columns an answer may cite."]
        if figures:
            lines.append(
                "  figures: " + ", ".join(f"{v:g}" for v in figures)
                + (" …" if len(figures) == self._CITABLE_FIGURES else ""))
        if columns:
            lines.append(
                "  columns: " + ", ".join(columns)
                + (" …" if len(columns) == self._CITABLE_COLUMNS else ""))
        lines.append(
            "  A figure not here is one this run has not measured. Arithmetic ON "
            "these is fine and the harness re-derives it; a number that appears "
            "from nowhere is what the finish gate refuses.")
        return "\n".join(lines)

    def _note_exploratory(self, feature: str, why: str) -> None:
        """Record that an inferential test ran without a prediction behind it.

        The observation already SAYS so. This is the same fact written where
        something other than the model can read it -- `_reported_as_confirmed`
        at the finish gate, and `LoopResult` for whoever reads the run.
        """
        if not feature:
            return
        if any(e.get("feature") == feature for e in self._exploratory_tests):
            return
        self._exploratory_tests.append({"feature": feature, "why": why})

    #: Words that turn a measured association into a claim that it was
    #: PREDICTED. An exploratory finding may be reported in full -- with its
    #: effect, its interval and its p-value -- and none of these is needed to do
    #: it. They are what distinguishes reporting a result from claiming the
    #: result was foreseen.
    _CONFIRMS = re.compile(
        r"\b(confirm(?:s|ed|ing|ation)?|as (?:we |I )?(?:predicted|expected|hypothesi[sz]ed)"
        r"|bears? out|validat(?:es|ed|ing)|verif(?:ies|ied)"
        r"|(?:our|my|the) (?:hypothesis|prediction) (?:was|is) (?:supported|correct|borne out))\b",
        re.I)

    def _reported_as_confirmed(self, answer: str) -> str:
        """An exploratory result presented as a prediction that came true.

        NOT A REFUSAL OF EXPLORATORY WORK. Exploration is how most findings
        start, the harness never blocks it, and this says nothing about an
        answer that reports one plainly. What it objects to is the one sentence
        the evidence cannot support: that the result was FORESEEN. The
        difference is not rhetoric -- a confirmed prediction and a discovered
        association carry different evidential weight, and only the harness
        knows which this run earned.

        Scoped to the sentence naming the feature, for the reason
        `antihallucination._sentence_of` records: keying on the whole answer
        lets one word anywhere convict every other sentence in it.
        """
        said = str(answer or "")
        if not said or not self._exploratory_tests:
            return ""
        hits = []
        for entry in self._exploratory_tests:
            feature = str(entry.get("feature") or "")
            if not feature:
                continue
            pattern = re.compile(r"[^.!?]*\b" + re.escape(feature) + r"\b[^.!?]*[.!?]", re.I)
            for sentence in pattern.findall(said):
                if self._CONFIRMS.search(sentence):
                    hits.append((feature, str(entry.get("why") or ""), sentence.strip()))
                    break
        if not hits:
            return ""
        lines = [
            "This answer reports an EXPLORATORY result as a confirmed prediction.",
            "",
        ]
        for feature, why, sentence in hits[:3]:
            lines += [
                f"  {feature}: {why}.",
                f"    you wrote: {sentence[:160]}",
            ]
        lines += [
            "",
            "The measurement stands and may be reported in full -- effect, interval "
            "and p-value. What it does not support is that it was predicted. State "
            "it as exploratory and the finish goes through.",
        ]
        return "\n".join(lines)

    def _lookup_registration(self, feature: str, *, target: str = "") -> Optional[dict[str, Any]]:
        """Find the registration covering `feature`, however it was keyed.

        Registrations are keyed by feature when the model gave one and by a
        positional 'h<n>' when it did not, and a plan's hypotheses name no
        feature at all — so an exact-key lookup reported genuinely
        pre-registered claims as exploratory. Falls back to a claim-text match
        and RECORDS that it did, because a name appearing in a sentence is
        weaker evidence than the model naming the column.
        """
        if not feature:
            return None
        direct = self.registered.get(feature)
        if direct and (not target or not direct.get("target")
                       or str(direct.get("target")) == target):
            return direct
        if target:
            direct = self.registered.get(f"{feature}->{target}")
            if direct:
                return direct
        for r in self.registered.values():
            if ((r.get("feature") or "") == feature
                    and (not target or not r.get("target")
                         or str(r.get("target")) == target)):
                return r
        word = re.compile(r"\b" + re.escape(feature) + r"\b", re.I)
        for r in self.registered.values():
            if r.get("feature"):
                continue
            if word.search(str(r.get("hypothesis") or "")):
                r["matched_by"] = "the feature name appears in the pre-registered claim"
                return r
        return None

    @staticmethod
    def _last_matching_registration_step(steps: list[Any], action: dict[str, Any]) -> Optional[int]:
        """Latest successful registration that matches this test call.

        Recovery is intentionally tool-level: two failed shapes of the same tool
        usually mean "stop spending steps". A hypothesis repair is the exception.
        If the model registers a corrected target/control/effect contract after a
        failed test, the next test is no longer "a third shape"; it is the first
        attempt under a new registered claim.
        """
        feature = str(action.get("feature") or "").strip()
        target = str(action.get("target") or "").strip()
        controls = sorted(str(c).strip() for c in (action.get("controls") or []) if str(c).strip())
        stratify_by = str(action.get("stratify_by") or "").strip()
        found: Optional[int] = None
        for step in steps or []:
            if getattr(step, "tool", None) != "record_hypothesis" or not getattr(step, "ok", False):
                continue
            args = getattr(step, "args", {}) or {}
            if str(args.get("feature") or "").strip() != feature:
                continue
            if target and str(args.get("target") or "").strip() != target:
                continue
            registered_controls = sorted(
                str(c).strip() for c in (args.get("controls") or []) if str(c).strip()
            )
            if controls != registered_controls:
                continue
            if stratify_by != str(args.get("stratify_by") or "").strip():
                continue
            found = int(getattr(step, "index", 0) or 0)
        return found

    def _registered_test_mismatch(
        self,
        pre: Optional[dict[str, Any]],
        *,
        target: str,
        controls: list[str],
        stratify_by: Optional[str],
        frame: Any,
    ) -> str:
        """Refuse a test that cannot adjudicate the registered hypothesis.

        The finish gate already blocks a confirmation when the model tests a
        different target or measure. That is too late: the wrong test has already
        consumed a step, entered the multiplicity denominator, and been shown to
        the model as if it were evidence for the registered claim. A registered
        claim is a contract for the next measurement, so the mismatch is an
        argument error before the measurement runs.
        """
        if not pre:
            return ""
        structured = pre.get("structured")
        wanted_target = str(
            pre.get("target") or getattr(structured, "target", "") or ""
        ).strip()
        if wanted_target and wanted_target != target:
            target_inputs = derived_inputs(self._steps_so_far, target)
            wanted_inputs = derived_inputs(self._steps_so_far, wanted_target)
            same_outcome_by_derivation = (
                wanted_target in target_inputs
                or target in wanted_inputs
            )
            if not same_outcome_by_derivation:
                return (
                    "test_hypothesis does not match the pre-registered hypothesis for "
                    f"{pre.get('feature') or 'this feature'}: it registered target "
                    f"{wanted_target!r}, but this call tests {target!r}. Use the "
                    "registered target, or derive it first with transform_data if it "
                    "does not exist yet."
                )
        wanted_controls = [
            str(c).strip()
            for c in (pre.get("controls") or getattr(structured, "controls", []) or [])
            if str(c).strip()
        ]
        if wanted_controls and sorted(wanted_controls) != sorted(controls):
            return (
                "test_hypothesis does not match the pre-registered controls: it "
                f"registered {wanted_controls}, but this call holds fixed {controls}. "
                "Run the registered adjusted test, or record a new hypothesis before "
                "testing a different adjustment set."
            )
        wanted_strata = str(
            pre.get("stratify_by") or getattr(structured, "stratify_by", "") or ""
        ).strip()
        if wanted_strata and wanted_strata != (stratify_by or ""):
            return (
                "test_hypothesis does not match the pre-registered stratification: "
                f"it registered {wanted_strata!r}, but this call uses "
                f"{stratify_by!r}."
            )
        wanted_measure = str(
            pre.get("effect_measure")
            or getattr(getattr(structured, "effect_measure", None), "value", "")
            or getattr(structured, "effect_measure", "")
            or ""
        ).strip()
        if wanted_measure == "odds_ratio":
            series = frame[target].dropna() if target in frame.columns else []
            levels = set(str(v).lower() for v in series.unique()) if hasattr(series, "unique") else set()
            binary = 1 <= len(levels) <= 2
            if not binary:
                return (
                    "test_hypothesis cannot produce the registered odds_ratio because "
                    f"{target!r} is not binary in this file. Derive a 0/1 target first "
                    "or record a hypothesis whose effect measure matches this outcome."
                )
            if not controls and not stratify_by:
                return (
                    "test_hypothesis cannot produce the registered odds_ratio on the "
                    "bivariate route. Pass the registered controls or stratification so "
                    "the multivariate/logistic path runs."
                )
        return ""

    # ------------------------------------------------------------------
    def _absent_named_inputs(self) -> tuple[str, ...]:
        """Paths THE USER'S OBJECTIVE named that are not in the workspace.

        Asked of the FILESYSTEM by the harness, at the door, once per run. It
        reads the objective and `stat`; it reads no model output at all.

        WHY THIS EXISTS. `has_grounding` is asked at both exits that end with
        an answer, and a False there is filed `ungrounded` -> `failed`. That is
        the right verdict for a run that only ever read its own output back,
        and it is the WRONG verdict for a run whose input is not there:
        `profile_dataset` on a missing path returns `capability_unavailable`,
        `list_files` grounds nothing by construction and must not (see
        `EvidenceKind.WORKSPACE_INDEX`), so no sequence of tool calls can carry
        such a run to any other door. MEASURED on the live corpus at
        `5bbed31`: 20 runs carry `runs.error LIKE 'ungrounded:%'`, 15 name a
        data path in the objective, and 9 of those correctly report that path
        absent -- "File not found", "The file <p> does not exist in the
        workspace" -- every one of them filed `failed`, under a next action
        ("Check the dataset is attached and readable") that contradicts the
        run's own correct finding.

        THE OBJECTIVE, NEVER THE ANSWER, and that is what keeps it out of
        expected-answer territory. FIELD_06 forbids matching "file not found"
        prose, and rightly: the next phrasing walks past it, and a string
        match on the model's words lets the model buy the door. The objective
        is the USER'S text, the path in it is the user's own, and whether that
        path exists is a fact the harness owns outright. A run that says a
        present file is missing gets nothing from this -- the `stat` succeeds
        and the run stays `ungrounded`.

        ANY missing input is enough. "Join A and B" with B absent cannot be
        answered as asked, so the set is reported rather than a count, and
        `stopped_detail` names them.

        NEITHER BRANCH INVENTS A REASON. A path that will not resolve inside
        the project root is a sandbox refusal, not an absence, and a `stat`
        that raises is a question the harness could not ask -- both fall
        through to the floor that was already there, which is the safe
        direction. `_FILENAME_RE` is `_judge_absence`'s own regex, imported
        rather than restated: one owner for "what looks like a data file",
        which is already the set of suffixes the absence judge decides over.

        ONE CALL, BOTH HALVES -- the shape `_refused_turn`'s docstring states.
        The DECISION and the RECORD of having looked are one event: without
        the ledger row, `run_health.assess`'s counterweight ("an abstention is
        a FINDING only if the run LOOKED", `evidence_count > 0`) would deny
        health to the very runs this opens the door for, and `run_status`
        'complete' beside `run_health` False is two definitions of "did this
        run work" disagreeing. The row is WORKSPACE_INDEX, so it is counted
        and can never be cited. Memoised because the two exits below must not
        be able to count the same look twice.
        """
        if self._absent_inputs is not None:
            return self._absent_inputs
        # One owner for "what looks like a data file": the absence judge's.
        from app.engines.antihallucination import _FILENAME_RE

        named: list[str] = []
        for m in _FILENAME_RE.finditer(str(self._objective or "")):
            if m.group() not in named:
                named.append(m.group())
        missing: list[str] = []
        for raw in named:
            try:
                if not wt.resolve_in_project(self.project_id, raw).exists():
                    missing.append(raw)
            except Exception:
                # Outside the root, or unstattable. Claims nothing either way.
                continue
        self._absent_inputs = tuple(missing)
        if missing:
            self.ledger.add(Evidence(
                kind=EvidenceKind.WORKSPACE_INDEX,
                content=("the harness resolved every path this objective names against "
                         "the workspace; absent: " + ", ".join(missing)),
                ref_id="workspace:objective",
            ))
        return self._absent_inputs

    def _settle_without_grounding(
        self, answer: str, grounded_reason: str, *, gate: Any = None,
    ) -> tuple[str, str]:
        """`(stopped_reason, stopped_detail)` for the two exits that end with an answer.

        ONE PLACE, because it was two. Both exits read `has_grounding` and
        picked between their own door and `ungrounded`, so the third outcome
        had to be added to both or the `unanswerable=true` branch would keep
        filing the same run differently from the plain finish -- the "one fact,
        two spellings" this file's comments name as its dominant defect class.

        THREE OUTCOMES, NOT TWO:

          * something grounded            -> the caller's own door, untouched.
          * nothing grounded, and a path the OBJECTIVE named is not in the
            workspace -> `unanswerable`. The question cannot be answered as
            asked, the harness established that itself, and `run_status` has
            called this door `complete` since MASTER DECISION 2: "Establishing
            that a question cannot be answered from the data is the most
            expensive thing this product does; a user who gets it has the
            answer they came for."
          * nothing grounded and every named input is there -> `ungrounded`,
            exactly as before. This is the floor `test_ungrounded_floor`
            pins and it does not move: DABstep unseen 61 and dev 70 both name
            no file, so both still land here.

        THE ANSWER MUST SAY SOMETHING. An empty answer is not a finding about
        an absent file, it is a run that returned nothing, and MEASURED on the
        live corpus 3 of the 20 `ungrounded` runs are exactly that
        (`loop-1fa20bd1fc`, `loop-5f55630816`, `loop-c9bf96ac9b`) -- the only
        three of the twenty where `failed` describes what happened. They keep
        it. `_finish_with_no_answer` already refuses this shape on the
        abstention door and this is the same rule at the settlement.

        WHY THIS IS NOT THE OTHER ROAD. Widening `GROUNDING_KINDS` so a
        workspace read can ground would release `has_grounding` itself -- and
        `has_grounding` gates the ground gate, `_partial_answer` and the
        assertion floor, not just this label. `ClaimKind.ABSENCE` is in
        `_NON_CERTIFYING_KINDS` for the matching reason one level in: an
        absence may be TRUE without being CERTIFIABLE, because the name is the
        writer's own choice. So the absence is RECORDED (the harness's look, as
        `WORKSPACE_INDEX`) and files the run honestly, and it buys no claim:
        the gate row travels unchanged, `certifiable` cannot move, and nothing
        in the answer becomes citable.
        """
        if self.ledger.has_grounding:
            # THE GROUNDED HALF, and it is the OTHER absence. A run that DID
            # measure something and then reports a negative result -- "no
            # column records X" -- has established an absence too, and the
            # model routinely forgets to set `unanswerable`. Filing that as
            # `finished` is not wrong the way `failed` was, but it is a
            # different finding and `run_status` treats the two doors
            # differently. `_grounded_absence_answer` is the reader of that
            # case; it already requires `has_grounding`, so the two branches
            # here are disjoint by construction and neither can shadow the
            # other.
            if self._grounded_absence_answer(answer, gate):
                return "unanswerable", ""
            return grounded_reason, ""
        missing = self._absent_named_inputs()
        if missing and str(answer or "").strip():
            return "unanswerable", (
                "the workspace holds no " + ", ".join(sorted(missing))
                + " — the harness resolved every path this objective names and that "
                  "one is not there, so the question cannot be answered as asked")
        return "ungrounded", _UNGROUNDED_DETAIL

    # ------------------------------------------------------------------
    def _ground_refusal(self, tool: str) -> str:
        """Why this call is not being made, when the run has observed nothing.

        THE ENFORCING HALF of the gate in `_next_action`. It re-decides nothing:
        `self._ground_gate` is the allow-list that turn already computed, and
        this only reads it. Recomputing reachability here would be a second
        judgement about one fact and the two would eventually disagree — the
        defect pattern `_reachable_this_turn` exists to avoid.

        It has to live on this side because the wire schema does NOT narrow what
        may be emitted: `_as_union`'s catch-all branch carries every tool left
        out of `reachable`, on purpose. Without this the gate would be advice.

        A refused turn costs the preamble and nothing else — no 28.6 KB
        observation is appended and none is re-sent on every later turn, which
        is where run 1829's 558,638 tokens actually went. It is still a CALL
        though, so the caller stops the run after `MAX_GROUND_REFUSALS` of them
        rather than bouncing to the ceiling; see the dispatch site. The gate
        releases itself the moment ANY evidence lands.
        """
        allowed = self._ground_gate
        if allowed is None or tool in allowed:
            return ""
        if tool == "finish":
            return (
                "NOT RUN. This run has not observed anything yet — no tool that can "
                "ground a claim has returned a result — so there is nothing for an "
                f"answer to rest on. THIS TURN STILL COST YOU A STEP. Measured across "
                "62 benchmark runs, four runs quit here at step 1-2 with 'Not "
                "Applicable' off a single document; one of them had the answer "
                "-0.94810300000017 sitting in a file it never measured. Ground "
                f"something first ({grounding_tool_list()}). If the question genuinely "
                f"cannot be answered from what is here, this door opens again at step "
                f"{_GROUND_BY} and you can say so then, with the attempt behind it."
            )
        return (
            f"NOT RUN. {_GROUND_BY} steps have gone by and this run has still observed "
            "nothing — no grounding tool has returned a result, so the evidence ledger "
            "is empty and any answer written now would be unsupported. Reading a data "
            "file in slices is what the last steps did and it grounds nothing: measured, "
            "one run paged 0.6% of a 23.5 MB CSV through six reads for 558,638 tokens "
            "and answered nothing, while `profile_dataset` on that same file returns "
            "~700 characters and grounds. A REFUSED CALL STILL COSTS A STEP.\n"
            f"Until something is measured, only these can run: {', '.join(sorted(allowed))}."
        )

    def _next_action(
        self, objective: str, dataset_path: Optional[str], history: list[str]
    ) -> Optional[dict[str, Any]]:
        """Ask the model for one action. Returns None if the layer could not answer.

        Every block appended here is a `Section` carrying its own category, so
        `ContextUsage` can report where the window went WITHOUT a second list
        of "what a prompt contains" kept beside this function. That second list
        is the defect this shape prevents: it drifts the moment either half
        gains a block, and both halves keep working while it does.
        """
        # THE BUDGET GOVERNOR. A read this run has finished with keeps its
        # opening and its closing and gives the middle back; the exact
        # `read_file` call that returns the middle is written into the gap, and
        # the reading ledger is told to stop claiming those bytes are still in
        # hand. One computation, two readers -- a second derivation in the
        # ledger would disagree first about exactly the file this touched.
        #
        # THE ORDER IS THE WHOLE DESIGN, AND IT WAS MEASURED THE WRONG WAY
        # ROUND FIRST. Compacting BEFORE the window walk frees budget, and a
        # budget walk spends what it is given: on an 8,000-token window the
        # freed room refilled with turns that used to be dropped and the prompt
        # came out 1,400 tokens BIGGER at turn 10 -- a change that helped at
        # 200k and hurt at 8k, which is a regression however good the headline
        # looked. Windowing FIRST means the turn set is byte-for-byte the one
        # this run would have had anyway, and the compaction is pure saving at
        # every window size.
        #
        # It also deletes a duplicate: `history_window` was called twice per
        # turn, here and again at the HISTORY block, and both answers are now
        # this one.
        # A MODEL SWITCH DROPS THE PREVIOUS MODEL'S TURNS, HERE, BEFORE ANY
        # BUDGET LOOKS AT THEM. Not compacted, not demoted, not distilled --
        # dropped. Every other compressor in this method makes a turn smaller
        # while keeping it recoverable, which is right for one model's own
        # record of its own work and wrong across a change of model: those turns
        # are another model's voice, reasoning and mistakes, and "recompile from
        # the run graph, not the previous transcript" forbids carrying them at
        # any size. What replaces them is the handoff forced below.
        #
        # `_history_ref` is kept so `switch_model` can fingerprint what it is
        # about to drop; `run()` owns `history` as a local and passes the same
        # list object every turn.
        self._history_ref = history
        if self._switch_mark:
            history = history[self._switch_mark:]
        _kept_turns, handing_off = history_window(history, self._window_tokens())
        # THE FORCED HANDOFF IS THE SWITCH'S WHOLE MECHANISM. `handing_off`
        # already means "the context this model had is not what it is getting",
        # and a switch is the strongest case of that: it is true even on turn 1
        # of a run with no history to truncate. So the switch reuses the flag
        # rather than adding a second answer to the same question -- which is
        # the defect the one-definition comment above this function is about.
        handing_off = handing_off or self._switch_pending
        _kept_turns, _demoted_reads = demote_finished_reads(
            _kept_turns, self._steps_so_far, self._delivered_bodies)
        # EVERY OTHER TOOL'S OLDER OBSERVATIONS, as an index into the step store.
        # `read_file` is already gone above and `distill.NOT_OURS` keeps this off
        # it, so the two never touch the same turn. Nothing is added to the
        # rules, the schema or the wire format. `_distilled` carries the
        # `source_ref`s for anything that wants the structured form; the prompt
        # itself only ever sees `_kept_turns`.
        #
        # THE RESOLVER IS CHOSEN, NOT DEFAULTED, and that is the one deviation
        # from PART 8.1 -- which offered both and said "prefer the store".
        # `observations()` IS the store read `distil_history` would do itself,
        # so passing `.get` here is the same one query and the same bytes; what
        # it buys is the fallback. An `AgentLoop` driven WITHOUT `workflows.py`'s
        # `on_step` callback -- every benchmark script and every direct caller --
        # has no rows, so every ref refuses and the whole patch is a no-op for
        # them. The in-memory map resolves at emit time exactly as the store
        # does. It is correct but NOT DURABLE: a later partial report or a
        # resumed run cannot follow those refs, which is why the store wins
        # whenever it has anything to say.
        _stored = distill.observations(self.run_id)
        _kept_turns, _distilled = distill.distil_history(
            _kept_turns, self._steps_so_far, self._delivered_bodies, self.run_id,
            resolver=(_stored.get if _stored else
                      {f"step-{s.index}:{s.tool}": s.observation
                       for s in self._steps_so_far}.get))
        # THE PROMPT IS COMPILED, NOT WRITTEN. Everything from here to the
        # `compile_prompt` call below computes the SAME values it always did, in
        # the same order, from the same engines; what changed is that they are
        # now locals handed to `prompt_compiler` instead of strings appended to
        # a list. The arrangement -- which block, in which order, under which
        # category -- lives in ONE place now. It lived in two for one wave, which
        # `tests/test_the_prompt_is_compiled_not_written.py` guarded and now
        # checks the wiring with instead: it builds the compiler's input from the
        # engines' own returns, so passing the wrong local into the wrong field
        # fails it.

        # WHAT THIS WORKSPACE HOLDS. Objects with identity, state and
        # provenance, read from the store.
        #
        # What stood here was `WORKSPACE:` plus a file tree — a filename and a
        # byte count. Every measured fact about those files reached the next
        # turn only as the agent's own prose in HISTORY, capped at the last
        # `_HISTORY_KEEP` turns, so by turn 12 "9,054 rows, target 'churned'"
        # had scrolled out and nothing replaced it. Worse, only UNTESTED
        # pre-registrations were rendered: a hypothesis this run had already
        # refuted was invisible, and re-testing it cost a step that bought
        # nothing. The store held all of it the whole time.
        state = workspace_state.build(self.project_id, dataset_path=dataset_path or self.dataset_path)

        # Past `_HISTORY_KEEP` turns the window starts DROPPING turns, and what
        # they established leaves the prompt with no record that it existed.
        # That is goal drift with a mechanism: the constraint the user gave at
        # turn 2, and the avenue ruled out at turn 5, are simply gone by turn
        # 14, so the run re-opens a dead end or answers a question nobody asked.
        #
        # The turns are not summarised -- summarising is what loses the specific
        # instruction. They are RE-DERIVED from the store as a structured
        # handoff: objective, plan with per-step status, what was ruled out and
        # why, and the open question. One source of truth, so this can never
        # disagree with the ledger.
        #
        # The trigger is the truncation point ITSELF rather than a step count or
        # a token threshold, because the truncation point is already where
        # information leaves; anything else would be a second, drifting
        # definition of "the context is full".
        # ONE DEFINITION, shared with the trim. The handoff fires exactly when a
        # turn is dropped, because the truncation point IS where information
        # leaves -- a separate threshold would be a second, drifting answer to
        # the same question, and the two would disagree the moment either moved.
        #
        # HOISTED, AND THE FLAG STAYS A SEPARATE GUARD. `handing_off` is what
        # suppresses the PLAN and PRE-REGISTERED blocks below -- not "the handoff
        # rendered to something". Collapsing the two into "is this text
        # non-empty" changes behaviour in the one case where `render()` comes
        # back empty: today both blocks are suppressed anyway, and a collapsed
        # version would emit them. So the text defaults to "" and travels beside
        # the flag rather than instead of it.
        handoff_text = ""
        if handing_off:
            handoff_text = build_handoff(
                self.project_id, self.run_id,
                # REQUIRED, not optional. Steps are persisted as they happen but
                # the pre-registration ledger is written only when the run ENDS,
                # so a mid-run handoff without this shows no pre-registered
                # hypotheses at all, and a fresh context quietly abandons -- or
                # re-registers -- claims this run already committed to. Same key
                # and shape `save_run_state` persists, so there is one spelling.
                live={
                    "preRegistration": self.pre_registration_report(),
                    # THE THREE FACTS THE STORE DOES NOT HAVE YET, for the same
                    # reason `preRegistration` is here: they are properties of
                    # the run in flight. The contract is written to the store
                    # only when the run ENDS, `_route`'s answer never reaches
                    # the store at all, and the session is a fact about the
                    # process. A handoff taken mid-run without them would tell a
                    # fresh context there was no typed target, no routing and no
                    # model -- three absences that are not true.
                    "objectiveContract": (
                        self._objective_contract.to_dict()
                        if self._objective_contract is not None else None),
                    "recommended": str((self.route or {}).get("action") or ""),
                    "session": self._session_block(),
                },
            ).render()

        # Skipped once the handoff is in: it already carries the plan with
        # per-step status and the untested pre-registrations, from the same
        # call. Three restatements of one fact cannot disagree, but they make
        # the prompt noisiest at exactly the point it is under most pressure.
        #
        # The plan is the spine: without it in the prompt, step 9 drifts off the
        # question step 1 was asked, and the pre-registered hypotheses stop being
        # the ones actually tested. The TEMPLATE moved to the compiler; the
        # SUPPRESSION is expressed the same way it always was, by the guard that
        # decides whether the body is computed at all.
        plan_approach = ""
        plan_progress = ""
        if self.plan_steps and not handing_off:
            plan_approach = getattr(self.plan, "approach", "")
            plan_progress = self.plan_progress()
        registered = [r for r in self.registered.values() if not r.get("tested")]

        # WHAT THIS WORKSPACE ALREADY ESTABLISHED that bears on THIS turn.
        #
        # `recall` was built, tested and never called — the twelfth
        # complete-but-unwired mechanism found in this codebase. Everything the
        # retriever indexed (findings, hypotheses, steps, messages, across every
        # run of this project) was written and never read back, which made the
        # whole index a write-only store.
        #
        # It is deliberately NOT a dump: `build_query` derives the subject from
        # this turn's objective and the dataset's own column names, and the
        # ladder drops anything that matched only on coinciding characters. A
        # turn that names no subject recalls nothing, which is the correct
        # amount for "hi".
        memory = ""
        try:
            memory = _recall.recall(
                self.project_id,
                understanding=self.understanding,
                objective=objective,
                # The model object, so the recall budget is a fraction of THIS
                # window rather than of the 32k conservative default.
                llm=self.llm,
            ).render()
        except Exception:  # recall must never be the reason a turn cannot run
            logger.debug("recall failed for %s", self.project_id, exc_info=True)

        # The file tree stays, BESIDE the state block rather than replaced by
        # it. They answer different questions: the state block covers the
        # objects the store knows about (datasets, models, pipelines), and the
        # tree covers everything else on disk — the scripts this run wrote, the
        # notes, the reports. Dropping it would leave `read_file` and
        # `edit_file` with nothing to name, which is how a run loses the script
        # it wrote two steps ago and writes it again.
        # The FILES tree says what EXISTS. The reading ledger says what this run
        # has already SEEN of it -- rebuilt every turn from the run's own steps,
        # so unlike an observation it never scrolls out of the history window.
        # Without it a document read at step 1 is invisible by step 10 and gets
        # read again; with it, a file larger than the observation cap is paged
        # deliberately instead of by accident.
        # THREE FACTS ABOUT THE SAME WORKSPACE, all rebuilt every turn so none
        # of them can scroll out of the history window: what EXISTS (and what
        # is in it), what has been READ, and what has been TRIED.
        #
        # AND THE THIRD IS NOW ITS OWN BLOCK. What has been TRIED is a RECOVERY
        # fact, not a fact about files, and it was concatenated into this Section
        # with the tree and the reading ledger -- so `RecoveryFactBlock` mapped to
        # nothing, no placement policy could move recovery facts, and no budget
        # could reserve for them. Splitting it costs NOTHING the model can see:
        # `PromptPlan` joins Sections with the same "\n\n" this concatenation
        # used, so the rendered prompt is byte-identical (proved by sha256 over
        # five turn shapes, BUILD_LEDGER §2). One Section boundary moved; zero
        # bytes moved.
        read_so_far = self._reading_ledger(self._steps_so_far, _demoted_reads)
        tried = self._attempt_ledger(self._steps_so_far)
        tree = wt.workspace_tree(self.project_id)

        # THE FACTS THE GATE WILL CHECK THE ANSWER AGAINST, shown to the model
        # that has to write it.
        #
        # `AntiHallucinationEngine.check` grounds every figure in the answer
        # against `self.ledger`, and until now this prompt consulted that ledger
        # for exactly one thing -- `has_grounding`, a boolean. The measurements
        # themselves reached the finish turn only as the agent's own prose in
        # HISTORY, which drops turns past `_HISTORY_KEEP`. So a run that
        # measured a figure at step 2 and wrote its answer at step 14 was judged
        # against a number it could no longer see.
        #
        # This is not the sixth repetition of "tell the model to behave
        # differently". It is data the model provably lacks: the operands it is
        # permitted to cite. Rebuilt every turn, so it cannot scroll out.
        citable = self._citable_facts()

        # BESIDE the handoff, not inside it, and emitted on EVERY turn including
        # the ones before a handoff exists.
        #
        # The handoff is a record of THIS RUN — objective, plan with per-step
        # status, what was ruled out, the findings, the files this run wrote. The
        # affordance block is a statement about the WORKSPACE: a credential in
        # the vault, a model with a fitted artefact, whether these rows carry a
        # clock, a withheld knowledge claim. Not one of those facts is in a
        # handoff, so this restates nothing (the rule that suppressed the plan
        # and pre-registration blocks) and folding it in would make a bounded,
        # reducible artifact carry something its reduction ladder has no ranking
        # for. It also has to be present at turn 1, where there is no handoff at
        # all — and turn 1 of an empty workspace is exactly when "there is no
        # dataset here, acquisition is the only move" needs saying.
        #
        # It sits after WORKSPACE because it is the same store read one level up:
        # the tree says which files exist, this says what having them makes
        # possible. Its own budget, from the same ContextBudget everything else
        # uses; empty when the workspace has nothing true to offer.
        affordances = _affordances.build(
            self.project_id,
            # The REAL enum, so a block can never name a tool this loop does not
            # have — the same derivation each subagent makes from its allow-list.
            tools=ACTION_SCHEMA["properties"]["tool"]["enum"],
            dataset_path=dataset_path or self.dataset_path,
            # The model object, so the block's budget is a twentieth of THIS
            # window. Without it `ContextBudget.detect()` falls to the default
            # 32k and the block takes the same 1,275 tokens on a 200k model,
            # dropping offers there was room for.
            llm=self.llm,
        )

        standing = self._multiplicity_standing()

        # HISTORY: most recent last, the tail being what the next decision
        # depends on. KEPT BY BUDGET, not by count -- see `history_window`, whose
        # answer (`_kept_turns`) is computed once at the top of this method and
        # read here. The header template and the join moved to the compiler.

        # THE STATIC PREAMBLE, derived for THIS turn rather than sent whole.
        # `affordances` is the input, which is why it is computed above and read
        # here: it is the module that already knows what this workspace can do,
        # so reachability is read off its answer instead of being decided a
        # second time (see `reachable_tools`).
        #
        # The reachable set changes only when the WORKSPACE changes — a
        # credential appears, a model is fitted, a profile records an ordered
        # column — so the stable prefix is still stable across most turns of a
        # run and still caches. It is deliberately not keyed on anything
        # per-turn: a prefix that changes every turn would miss the prompt cache
        # on every turn, which is a bigger bill than the one being cut.
        reachable = reachable_tools(
            ACTION_SCHEMA["properties"]["tool"]["enum"],
            dataset_path=dataset_path or self.dataset_path,
            affordance_block=affordances,
            objective=objective,
        )
        # A RUN THAT HAS OBSERVED NOTHING IS NOT OFFERED THE TOOLS THAT OBSERVE
        # NOTHING. `reachable` feeds BOTH `compressed_rules` (the prompt) and
        # `compressed_action_schema` (the wire schema), so this both takes
        # `read_file`'s specification out of the prompt and puts the grounding
        # tools' specifications in.
        #
        # IT IS NOT, BY ITSELF, STRUCTURAL, and that was measured rather than
        # assumed: the enum a provider validates against is still the WHOLE enum
        # (see `compressed_action_schema`), so `compressed_action_schema(
        # {'profile_dataset','finish'})` admits `read_file` and a gate that
        # stopped here would be one more prompt-level
        # nudge, which is the thing this codebase has measured ~7 times as not
        # working. So the verdict is RECORDED in `self._ground_gate` and
        # enforced where the action is dispatched — see `_ground_refusal`. One
        # judgement, made here, read there.
        #
        # Two halves, and the second is not a softer version of the first:
        #   - before `_GROUND_BY`, only the FINISH door closes. Four measured
        #     runs (1871, 25, 2761, 1738) finished at step 1-2 with "Not
        #     Applicable" off a single .md file — 1871's expected answer was
        #     -0.94810300000017. That bail-out was wrong, not honest. The
        #     restriction self-releases at step `_GROUND_BY`, where the run
        #     either has evidence or has the narrowed set to get some.
        #   - at `_GROUND_BY`, the set narrows to the grounding tools.
        #
        # THE GUARD IS LOAD-BEARING. With no dataset and no affordances,
        # `_ALWAYS_REACHABLE` contains no grounding tool at all, the
        # intersection is bare `finish`, and a gate that fired there would offer
        # the model nothing to do and take away the only exit. It declines.
        # ONE RESET FOR THE WHOLE TURN, not one line per field. `begin_turn`
        # clears every field `RunState._PER_TURN` names, so a per-turn field
        # added later is reset because it was DECLARED per-turn — not because
        # someone remembered to add a second line here beside this one. That
        # remembering is how a value meant to last one turn became a
        # process-lifetime cap once already.
        self.state.begin_turn()
        if not self.ledger.has_grounding:
            only_grounding = reachable & (_LOCAL_GROUNDING | {"finish"})
            if only_grounding - {"finish"}:
                # STEPS TAKEN, NOT HISTORY ENTRIES. `_GROUND_BY` is a number of
                # STEPS and `history` is not a step count — this file says so
                # itself, 300 lines down: "`history` takes appends that are not
                # steps (the last-step notice, the gate refusals), so index N of
                # one list is not index N of the other". Two consequences, both
                # real before this round:
                #
                #   * `_workspace_triage_note` is appended before step 1, so on
                #     a workspace holding any file this gate narrowed one step
                #     EARLIER than on an empty one. A gate that fires at a
                #     different step depending on whether the user attached a
                #     readable file is keyed on the workspace, not on the run;
                #   * every gate refusal appended its own entry, so a run that
                #     bounced moved the gate again.
                #
                # `_steps_so_far` is the same list object as `result.steps`, so
                # it cannot drift from the loop's own count.
                if len(self._steps_so_far) >= _GROUND_BY:
                    reachable = only_grounding
                    self._ground_gate = frozenset(only_grounding)
                else:
                    reachable -= {"finish"}
                    # An ALLOW-list either way, so one field carries both halves
                    # and the dispatch side needs no second opinion about which
                    # half fired. Before `_GROUND_BY` everything is allowed
                    # except the exit.
                    self._ground_gate = frozenset(
                        set(ACTION_SCHEMA["properties"]["tool"]["enum"]) - {"finish"})
        # THE SAME SET the prompt and the schema were built from, kept so a
        # failed call can be told whether the model had ever seen that tool's
        # arguments. Recomputing it at the failure site would be a second
        # judgement about one fact, and the two would eventually disagree.
        self._reachable_this_turn = frozenset(reachable)
        self._ever_reachable |= set(reachable)
        # THE ROUTER. Here and nowhere else: `reachable` is final on this line
        # and is the set the prompt and the wire schema below are built from,
        # so the route cannot be offered for a tool this turn did not offer.
        # Costs nothing the model pays for -- see BUILD_ROUTER Part III, where
        # asking the model instead was priced at +644 to +1,225 preamble tokens
        # because `_as_union` repeats a top-level property on all 31 branches.
        self.route = self._route(reachable, self._steps_so_far)
        if self.route is not None:
            self._route_log.append({**self.route, "turn": len(self._steps_so_far)})
        # THE COMPILE. Typed state in, prompt out. Nothing above was recomputed
        # for this call and no engine call moved -- `affordances` is still
        # computed before `reachable`, because reachability is read off its
        # answer. What the compiler adds over the list of appends it replaces is
        # that the arrangement is now addressable: every block carries a kind, a
        # category and an anchor, so a budget can name a slice and a profile can
        # order or omit one. The default profile emits exactly what the appends
        # emitted.
        compiled = prompt_compiler.compile_prompt(
            prompt_compiler.PromptState(
                objective=objective,
                dataset_path=dataset_path or "",
                # THE CONTRACT THIS RUN ALREADY FILED, at the parse above,
                # before the first tool call. Rendered, never re-extracted:
                # re-parsing here would produce a DIFFERENT contract under the
                # same run and void the pre-registration, which is the warning
                # `ObjectiveContract.from_dict` carries word for word.
                #
                # THE GUARD ON `parsed` IS LOAD-BEARING. `__str__` returns
                # "objective NOT PARSED: ..." for an unparsed contract, and
                # putting that in a prompt tells the model the harness is
                # broken instead of telling it nothing.
                # `requirement()`, NOT `str()`. The log form is pipe-delimited
                # (`answer: account | about x | as a mean | per y`) and the
                # model that was told "THE ANSWER HAS TO BE:" that returned
                # exactly it, figures and all gone -- measured on the user's
                # own near-miss review run. The prompt had asked for a syntax
                # the harness did not mean. `requirement()` says what the
                # answer must ESTABLISH, in prose, with no delimiter to copy.
                # It returns "" when nothing parsed, which is why the `parsed`
                # guard is now redundant and kept anyway: two readers of one
                # fact, agreeing cheaply.
                objective_contract=(
                    self._objective_contract.requirement()
                    if self._objective_contract is not None
                    and getattr(self._objective_contract, "parsed", False)
                    else ""),
                workspace_state=state,
                handing_off=bool(handing_off),
                handoff=handoff_text,
                plan_steps=bool(self.plan_steps),
                plan_approach=plan_approach,
                plan_progress=plan_progress,
                untested=[(r["hypothesis"], r["falsifier"]) for r in registered],
                recall=memory,
                workspace_tree=tree,
                read_ledger=read_so_far,
                attempt_ledger=tried,
                citable=citable,
                affordances=affordances,
                standing=standing,
                history_kept=_kept_turns,
                history_len=len(history),
                reachable=frozenset(reachable),
            ),
            # THE ARM, IF ONE WAS SELECTED; otherwise derived from the model as
            # before. Two ways in, one resolution, and the name it resolved to
            # is recorded so a run artifact says which packet it ran.
            prompt_compiler.PROFILES[self._prompt_profile_name]
            if self._prompt_profile_name
            else prompt_compiler.profile_for(getattr(self.llm, "model", "")),
        )
        prompt, schema = compiled.plan, compiled.schema
        self.prompt_profile = (
            self._prompt_profile_name
            or prompt_compiler.profile_for(getattr(self.llm, "model", "")).name)
        # THE CLAIM, CHECKED ON THE BYTES RATHER THAN ASSERTED IN A COMMENT.
        # "The model never owns continuity" is only true if the previous model's
        # prose is genuinely absent from the prompt the new one receives, and in
        # this codebase the prose is usually right and the code drifted. So it
        # is checked once, on the first prompt built after a switch, against the
        # text that is about to be sent. Once and not every turn: the dropped
        # turns are gone from `history` by the second turn, so a later check
        # would be asking whether a list that no longer exists came back.
        if self._switch_pending:
            _model_session.assert_no_transcript(prompt.full_text(), self._switch_probes)
            self._switch_pending = False
            self._switch_probes = ()
        # THE MINIMUM CONTRACT, DECLARED ONCE AND EARLY. Arithmetic this harness
        # could always have done and never did: subtract its own fixed overhead
        # from the window it detected. A model that cannot hold the preamble
        # fails somewhere downstream with a provider error that names none of
        # this; the contract names the shortfall in tokens instead. Reported, not
        # raised -- the provider is the authority on its own limit, and refusing
        # a run on our own estimate would reject work that would have succeeded.
        if self._min_contract is None:
            self._min_contract = prompt_compiler.minimum_contract(
                self._window_tokens(), reachable)
            if not self._min_contract.runs:
                logger.warning("model minimum contract: %s", self._min_contract.report())

        # What the finish turn will cost, measured on the prompt actually sent.
        # The client appends the wire schema to the stable prefix and charges
        # the budget for the whole thing, so the reserve counts both halves or
        # it under-reserves by ~1,100 tokens and the answer is the thing that
        # does not fit.
        measured = preamble_tokens(reachable) + estimate_tokens(prompt.volatile_text())
        if self._last_prompt_tokens:
            self._prompt_growth = max(self._prompt_growth, measured - self._last_prompt_tokens)
        self._last_prompt_tokens = measured

        # WHERE THE WINDOW WENT, measured on the prompt that is about to be
        # sent — not modelled, not estimated from a previous turn. Recomputed
        # every turn because that is the only way it can be true: a panel
        # refreshed on some other schedule reports the shape of a prompt that no
        # longer exists.
        #
        # The wire schema is passed in separately because it is not a prompt
        # block: the client attaches it to the request as a native
        # structured-output field. The provider still bills it (measured: ~1,986
        # tokens, about a third of a small prompt), so a panel that leaves it
        # out under-reports by exactly that much.
        self.context_usage = ContextUsage.measure(
            prompt,
            schema_tokens=estimate_tokens(json.dumps(schema)) if schema else 0,
            llm=self.llm,
            spend=run_spend(self.scope, self.budget),
        )
        if self.context_usage.over_window:
            # Reported, never raised. The provider is the authority on its own
            # limit and refusing here on our own estimate would reject valid
            # work over a counting error — but a run that silently walks into a
            # truncated prompt is the failure that killed alpha task 01A.
            logger.warning(
                "context over window by ~%d tokens; largest: %s",
                self.context_usage.over_window,
                ", ".join(
                    f"{c.title} {c.tokens}"
                    for c in over_budget_categories(self.context_usage)
                ),
            )

        res = self.llm.complete(prompt, schema=schema, budget=self.budget)
        data = res.data
        # A SINGLE-ELEMENT LIST IS THE ACTION, WRAPPED.
        #
        # The action schema is an `anyOf` of per-tool objects, and providers
        # sometimes satisfy that by returning `[{...}]` rather than `{...}` —
        # this codebase has already seen it once as
        # `$: expected type ['object'], got list`. The model chose a tool and
        # filled its arguments; an array around it is a serialisation quirk,
        # not a failure, and throwing the run away for it discards a decision
        # that was correct.
        #
        # Exactly one element, never more: two actions in one response is a
        # model emitting more than the one action per turn this loop allows,
        # and silently taking the first would hide that.
        if res.ok and isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict):
            logger.info("unwrapped a single-element action array from the provider")
            data = data[0]

        if not res.ok or not isinstance(data, dict):
            # NEVER an empty reason. `res.reason` is set on the failure paths,
            # but `ok` with a non-dict payload is a SUCCESS path — so this
            # logged "Agent loop halted:" with nothing after it, `classify_stop`
            # saw no reason and defaulted to `model_unavailable`, and a run
            # died reporting a provider outage that had not happened.
            self._last_reason = res.reason or (
                f"the model layer returned {type(data).__name__} where one action "
                f"object was required"
                + (f" ({len(data)} items)" if isinstance(data, list) else "")
            )
            # The layer's own cause, carried as a value. `res.ok` with a non-dict
            # payload is a SUCCESS path and has no kind, which is correct: that
            # is the unrecognised case `classify_stop` reads the prose for.
            self._last_kind = getattr(res, "kind", "")
            logger.info("Agent loop halted: %s", self._last_reason)
            return None
        return data

    # ------------------------------------------------------------------
    @property
    def state(self) -> RunState:
        """THIS THREAD'S run state.

        A thread inside `_detached_evidence` sees its own `RunState`; every
        other thread, the parent running the loop included, sees the real one.
        That is the whole isolation, and it is now a property of the RECORD
        rather than of a list of names.

        WHAT IT REPLACED. `_DETACHABLE` named seven fields -- ledger,
        tests_run, first_test_step, uncounted_tests, registered, adjudications,
        walk_forward -- and isolated exactly those. `RunState` held twenty-two
        MORE, every one of them process-shared, and two were demonstrably
        written from subagent threads: `rate_clashes`, which is a GATE INPUT and
        could bounce the parent's finish over figures appearing in no step of
        this run, and `step_produced`, one list appended from up to four
        concurrent delegations and then read into `Step.produced`. A field added
        beside the seven was shared without anyone deciding it should be, and
        nothing said so. Inverting the default is the fix: isolation is what a
        field GETS by being on this record.

        No swapping, so nothing to put back wrongly: the overlay lives on the
        thread and disappears with it.
        """
        # `_tls` via getattr: a subclass that builds a loop WITHOUT `__init__`
        # (several tests do) still has to be able to set and read `state`, and a
        # property that depends on construction order is a property that raises
        # on the object it was meant to serve.
        overlay = getattr(getattr(self, "_tls", None), "state", None)
        return overlay if overlay is not None else self._state

    @state.setter
    def state(self, value: RunState) -> None:
        # Rebinding from inside a detachment must replace the THREAD's record,
        # not write a subagent's state into the parent's slot -- the bug the
        # whole mechanism exists to stop, in its one remaining shape.
        if getattr(getattr(self, "_tls", None), "state", None) is not None:
            self._tls.state = value
        else:
            self._state = value

    @contextmanager
    def _detached_evidence(self):
        """Run tools whose results may NOT become this run's evidence.

        TWO CALLERS, one sentence. A subagent runs under this because its work
        is not this run's; `_execute` runs a provenance-refused step under it
        because a measurement over a file the model invented is not evidence
        either.

        A subagent holds the parent's `_execute`, and `_execute` writes the
        parent's run state directly (`self.ledger.add_profile(...)`,
        `add_test(...)`, `tests_run.append(...)`). Shared, a subagent's
        `profile_dataset` certified the parent's answer at confidence 1.0 for a
        figure that appears in no step of this run — a summary grounding the
        claim it was written to support, which is the exact collapse the
        provenance system exists to prevent.

        A WHOLE FRESH RECORD, not seven named fields. The old form listed the
        fields it isolated, so every other fact a run knows — `rate_clashes`,
        `step_produced`, the refusal counters — stayed shared, and the list was
        the only thing standing between a new field and silent cross-thread
        corruption. Now the thread gets its own `RunState` and anything that
        must cross back does so by an explicit, named copy-back at the
        delegation site (`learn_columns`, `_adopt_provenance`) — a line a reader
        can find.

        Yields the detached record, because dropping it silently is the other
        way to be wrong: see `_declare_subagent_tests`.
        """
        # PER-THREAD, not swapped on `self`. The old form saved these fields,
        # replaced them, and restored them on exit — correct for one caller and
        # destructive for two, because the second to finish restores what IT
        # saved, which is the first one's DETACHED state. Measured: a parent
        # holding one real observation ended a two-thread run holding subagent
        # A's ledger, its own evidence gone, nothing raised.
        detached = RunState()
        # THE OBJECTIVE TRAVELS, because it is not evidence — it is what the run
        # was asked, and `flow_inspector`'s reviewer reads it off the state to
        # judge whether a reshape serves the question. Copied in rather than
        # copied back: reading it cannot corrupt the parent.
        detached.objective = self.state.objective
        # AND SO DOES THE AUTHORSHIP RECORD, in BOTH directions. It is not
        # evidence either -- it is what the run already knows about the
        # workspace, and blanking it here makes the taint invisible to exactly
        # the code that runs under a detachment. MEASURED while building this: a
        # provenance-REFUSED `profile_dataset` runs detached, `_may_record` asks
        # `_authored_by_the_model`, the detached record said "nobody wrote that"
        # and the fabricated file's columns went into the persistent dependency
        # graph -- the refusal's other half, undone by its own isolation.
        detached.model_written = set(self.state.model_written)
        detached.acquired = set(self.state.acquired)
        # NESTED DETACHMENTS RESTORE, rather than clear. A delegation inside a
        # delegation on one thread must return to the OUTER detachment and not
        # to the parent's real state.
        previous = getattr(self._tls, "state", None)
        self._tls.state = detached
        try:
            # The flow record detaches WITH the state, and has to be said out
            # loud because the engines do not read it off `self.state` -- they
            # reach it through a ContextVar, which a `with` block is what resets.
            # Without this a subagent's `transform_data` mirrors its reshape into
            # the parent's flow: the same collapse as the reviewer's
            # `profile_dataset` landing in the parent's evidence ledger.
            with _fi.run_scope(detached.flow):
                yield detached
        finally:
            self._tls.state = previous

    def _adopt_provenance(self, detached: RunState) -> None:
        """Take a delegation's AUTHORSHIP record, and nothing else.

        The one fact that must cross the boundary in this direction. Everything
        else a subagent learned is detached on purpose — its measurements are
        not this run's evidence — but who wrote which file is not a measurement,
        it is the parent's protection, and a file the subagent authored must
        stay unciteable after the delegation returns rather than only during it.

        `acquired` crosses for the same reason in the other direction: a file
        the subagent FETCHED is the user's data, not the model's, and without
        this the parent's mtime diff would see it appear during the delegate
        step and quarantine it.

        Named and explicit, which is the point: a reader asking what crosses a
        delegation boundary reads this method and `learn_columns`, not a list of
        field names somebody kept up to date.
        """
        self._model_written |= detached.model_written
        self._acquired |= detached.acquired

    def _declare_spent_tests(
        self, source: str, step_index: int, detached: RunState, detail: str
    ) -> None:
        """Record multiplicity this run cannot count but which was still spent.

        ONE WRITER, because there are now two spenders and they were drifting.
        A subagent's tests are excluded from the denominator because they were
        measured against evidence this run never saw; a REFUSED step's are
        excluded because its evidence was thrown away. Different reasons, same
        obligation — an FDR figure that quietly ignores spent tests is
        understated, which is the one direction it must never be wrong in.

        MEASURED: the refused caller read `refused.ledger` and dropped
        `tests_run` and `uncounted_tests` on the floor, so a model could spend
        unlimited tests against files it authored and the run reported a
        denominator of zero for them. Detached is not the same as never
        happened.
        """
        sites = len(detached.tests_run) + sum(
            int(u.get("detected_call_sites") or 0) for u in detached.uncounted_tests
        )
        if not sites:
            return
        self.uncounted_tests.append({
            "source": source,
            "step": step_index,
            "detected_call_sites": sites,
            "counted_in_denominator": False,
            "detail": detail.format(sites=sites),
        })

    def _declare_subagent_tests(
        self, name: str, step_index: int, detached: RunState
    ) -> None:
        """Declare false-discovery budget a subagent spent that this run cannot count.

        Its p-values do not belong in this run's denominator — they were measured
        against evidence this run never saw — but they were still spent, and an
        FDR figure that quietly ignores them is understated, which is the one
        direction it must never be wrong in. Declared, never counted: "outside
        the denominator" and "did not happen" are different facts.
        """
        self._declare_spent_tests(
            f"subagent:{name}", step_index, detached,
            f"The {name} subagent ran {{sites}} statistical test(s)/call site(s) in its own "
            "context. None entered this run's Benjamini-Hochberg denominator — they were "
            "measured against evidence this run never saw — so the correction reported "
            "here is a floor, not a count.")

    # ------------------------------------------------------------------
    #: How many delegations may be in flight at once. Not a budget -- that is
    #: `_affordable_delegations` -- but a bound on how hard one step may lean on
    #: the provider, which rate-limits per key and answers a burst with 429s
    #: that the run then pays for twice.
    MAX_PARALLEL_DELEGATIONS = 4

    def _delegations(
        self, action: dict[str, Any]
    ) -> tuple[list[tuple[str, str]], Optional[tuple[str, bool, Optional[str]]]]:
        """Every {subagent, objective} this action asks for, validated as a SET.

        ALL OF THEM, BEFORE ANY OF THEM RUNS. A three-way delegation with one
        bad name would otherwise be two subagents' worth of budget spent and
        then a refusal -- the refusal happening after the damage, which is the
        defect class this file keeps meeting. Nothing here spends anything: it
        returns the whole list or the reason none of it ran.

        The first job is the plain `subagent`/`objective` pair, so the single
        form the model already emits is unchanged and is still what the
        one-delegation case costs. `also` is the rest.

        Returns (jobs, refusal). Exactly one of them is meaningful.
        """
        raw: list[Any] = [{"subagent": action.get("subagent"),
                           "objective": action.get("objective")}]
        also = action.get("also")
        # A model that means "one more" reaches for an object as often as for a
        # list of one. Both say the same thing and neither is a mistake worth
        # spending a turn on.
        if isinstance(also, dict):
            also = [also]
        if isinstance(also, list):
            raw.extend(also)

        jobs: list[tuple[str, str]] = []
        for i, job in enumerate(raw):
            # WHICH ONE. With `also` the model needs to know which entry it got
            # wrong; "No subagent named ''" against a three-item list names
            # nothing and the repair is a guess.
            where = "in 'subagent'" if i == 0 else f"in also[{i - 1}]"
            if not isinstance(job, dict):
                return [], (
                    f"Each entry in 'also' is an object with 'subagent' and "
                    f"'objective'; also[{i - 1}] is a {type(job).__name__}. "
                    "Nothing was delegated.",
                    False, "InvalidArguments",
                )
            name = str(job.get("subagent") or "").strip()
            sub_objective = str(job.get("objective") or "").strip()
            if name not in _subagent.SPECS:
                # The catalogue travels WITH the refusal, rather than a pointer
                # at the tool list: compression reduces `delegate` to its
                # headline on most turns and drops the subagent catalogue
                # attached to it, so "read the tool list" would name a
                # description that is not in the model's context and cannot be
                # got into it (house rule 6). Same text, from
                # `subagent.catalogue()`, so there is no second list to drift.
                return [], (
                    f"No subagent named {name!r} ({where}). Nothing was delegated. "
                    "Pass one of these — read what they are for here, not in the "
                    "tool list, which does not carry them on this turn:\n"
                    + _subagent.catalogue(),
                    False, "InvalidArguments",
                )
            if not sub_objective:
                # The objective is the ONE input a subagent has: it is denied
                # this conversation by construction, so an empty objective is a
                # worker with no task spending the run's budget — and an
                # adversary run that way came back 'stands', i.e. an empty
                # grader clearing a finding. `record_hypothesis` refuses a
                # missing falsifier for exactly this reason.
                return [], (
                    f"delegate needs 'objective' {where} — the whole task for the "
                    f"{name} subagent, in words. It sees nothing of this "
                    "conversation, so name the file, the column and what you want "
                    "decided. Nothing was delegated.",
                    False, "InvalidArguments",
                )
            jobs.append((name, sub_objective))
        return jobs, None

    def _affordable_delegations(
        self, jobs: list[tuple[str, str]]
    ) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
        """Split `jobs` into the ones the CALL budget can fund and the rest.

        THE CHECK AND THE SPEND ARE NOT THE SAME MOMENT. Run one at a time that
        gap is harmless: the budget is consulted per call under its own lock, so
        the ceiling holds. Run four at once and all four pass "there is room"
        before any of them spends, and the overshoot is however many were in
        flight — a ceiling whose whole job is to stop a runaway, exceeded by a
        factor of the parallelism. So the budget is divided BEFORE anything
        launches, using the only figure known in advance: each spec's own
        `max_steps`, which is the most calls that subagent can make.

        `FINISH_CALLS` comes off the top because the run still has to answer.
        Spending the last call on a delegation leaves a run that measured
        everything and can say nothing.

        NEVER RETURNS AN EMPTY FIRST LIST while there is a job. The leading
        delegation always launches and the budget layer refuses it in its own
        words if there is genuinely no room; a second refusal path written here
        would give the model a different message for the same fact, and a `for`
        loop that drops everything is how a step silently does nothing.
        """
        if self.budget.max_calls is None:
            return jobs, []
        left = self.budget.max_calls - LEDGER.totals(self.scope).calls - FINISH_CALLS
        affordable: list[tuple[str, str]] = []
        for job in jobs:
            cost = _subagent.SPECS[job[0]].max_steps
            if affordable and cost > left:
                break
            left -= cost
            affordable.append(job)
        return affordable, jobs[len(affordable):]

    # ------------------------------------------------------------------
    def _execute(
        self, tool: str, action: dict[str, Any], step_index: int = 0
    ) -> tuple[str, bool, Optional[str]]:
        """Run one tool, and let it write this run's state only if provenance allows.

        THE ONE GATE. A tool records what it measured rather than only what it
        printed — a grouped aggregate is a ranking, a lead-lag covers N periods,
        a transform created these columns — and that intent is right: the figure
        is in the tool's own output, not in the prose the model reads back. But
        the writes went straight to `self.ledger` from inside the dispatch,
        which runs BEFORE `run` decides whose file this was. A step could be
        refused as a laundered read of a model-authored CSV and bank a ranking
        over that same CSV in the same breath, and `has_grounding` then carried
        the run past the zero-evidence floor on the ranking it had just refused.

        ASKED FIRST, NOT AFTER. The question `_provenance` answers is about the
        file and the steps already taken — who wrote it, does its procedure
        replay — so nothing in this step's execution can change the answer, and
        asking before the dispatch means the refusal can take away the STATE the
        tool writes into rather than trying to unpick the writes afterwards.

        REFUSED MEANS IT WRITES INTO A VOID, via the same `_detached_evidence`
        the subagent runs under: seven fields, "the results of this may NOT
        become this run's evidence", already enumerated in one place. That
        matters beyond the ledger — `test_hypothesis` over a refused file also
        appends a p-value to the Benjamini-Hochberg denominator and ADJUDICATES
        a pre-registered hypothesis, and a verdict reached over a fabricated
        file was being written to the knowledge graph and to the persistent
        program ledger ("still answerable in six months"). Detaching
        `registered` empties the lookup those side effects hang off, so they
        never fire. Staging only the ledger left that half of the same defect
        open.

        Nothing is asked of the `ledger.add` / `add_test` / `tests_run.append`
        calls inside the dispatch, which is the point: one added next round is
        gated because it is inside, not because whoever wrote it remembered a
        rule. A second copy of the taint test per call site is the duplication
        this codebase keeps being bitten by.

        THE COLUMN NAMES SURVIVE THE REFUSAL, and only the names — see
        `EvidenceLedger.learn_columns`. Dropping them made the entity gate deny
        the existence of a column the harness had just read off disk, which
        blocks a claim with no figure in it at all.

        Returns (observation, ok, error_class), unchanged: every branch returns
        the REAL result, because a model told its broken script worked will
        build on sand. A refused step still reports itself honestly to the
        model; what it may not do is leave a trace the answer can cite. The
        detachment does cost that step accurate cross-step bookkeeping in its
        own prose (its MULTIPLICITY line counts only itself), which is the right
        side to be wrong on for a step whose measurements are being thrown away.
        """
        admit, verdict = self._provenance(action)
        if not admit:
            with self._detached_evidence() as refused:
                observation, ok, error_class = self._produced_something(
                    tool, action, step_index)
            # AUTHORSHIP IS NOT EVIDENCE, so it survives the refusal. A refused
            # step can still WRITE a file -- and a file written during a step
            # this run already declined to ground is the last one that may come
            # back clean. Read off the detached record because that is where the
            # dispatch reported into.
            self._record_authorship(tool, action, refused.step_produced)
            self.ledger.learn_columns(refused.ledger.known_columns_original())
            self._declare_spent_tests(
                f"refused:{tool}", step_index, refused,
                "{sites} statistical test(s) were run against a file this run "
                "authored and refused to ground. Their p-values are not in the "
                "Benjamini-Hochberg denominator — the evidence was discarded — but "
                "they were spent, so the correction reported here is a floor.")
            if refused.ledger.items:
                logger.info("refused %s evidence measured over model-authored %s",
                            tool, self._named_source(action))
                # AND THE MODEL IS TOLD. This used to be a `logger.info` and
                # nothing else: the observation went back byte-for-byte, so a
                # profile of a file this run had written looked exactly like a
                # profile of the user's own data, and the fact that none of it
                # could ground anything was in a log the model cannot read.
                #
                # Measured on a paper reproduction: the agent downloaded its
                # dataset with a script instead of `fetch_source`, which made
                # every derived file model-authored, and then measured those
                # files SIX times across 39 steps. Each measurement came back
                # looking successful. The run ended "39 steps in and nothing has
                # been established" — the harness knew that at step 8 and did
                # not say so until the ceiling.
                #
                # This is the same rule the rest of this file already follows:
                # a refusal names the edit that would lift it. Without the last
                # sentence the notice is a complaint; with it, it is a route.
                observation = (
                    f"{observation}\n\n"
                    "NOTE — NOTHING ABOVE WAS RECORDED. This measured "
                    f"{self._named_source(action)}, which THIS RUN wrote rather than "
                    "the user supplying it, so the figures above cannot ground a "
                    "finding and are not in this run's evidence. They are real "
                    "numbers about a real file; they are just not admissible, and "
                    "repeating the measurement will not change that.\n"
                    "TO GET A GROUNDED FIGURE: measure a file the run did not "
                    "author. If it came from the web, re-acquire it with "
                    "fetch_source(url), which records the URL, the sha256 and the "
                    "licence and makes it admissible; if it is a file you derived, "
                    "the derivation has to replay from the user's originals before "
                    "anything read off it counts."
                )
            return observation, ok, error_class
        # Where this step's rows start, so the ones it adds can be stamped with
        # the replay that licensed them. `verdict` is None for an ordinary file
        # the model never touched, and there is nothing to disclose about that.
        mark = len(self.ledger.items) if verdict is not None else None
        # WHERE THIS STEP'S REPORTED OUTPUTS START. `step_produced` is per-STEP
        # for the parent loop but `_execute` re-enters once per subagent tool
        # call inside one parent step, so the slice -- not the whole list -- is
        # what THIS tool reported.
        _reported_from = len(self._step_produced)
        observation, ok, error_class = self._produced_something(
            tool, action, step_index)
        self._record_authorship(tool, action, self._step_produced[_reported_from:])
        if mark is not None:
            self.ledger.disclose_provenance(mark, verdict.as_meta())
        return observation, ok, error_class

    def _refused_turn(
        self, result: "LoopResult", history: list[str], i: int, tool: str,
        thought: str, action: dict[str, Any], observation: str,
        options: Collection[str] = (),
    ) -> None:
        """A turn the harness refused BEFORE the tool ran: to HISTORY and to the
        step record, in one call, because they are one event.

        MEASURED, FIELD_01 F7: 11 of 46 recorded run-units have a hole in
        `index` -- `dabstep_1681` is missing three -- because
        `result.steps.append(step)` is reached only on turns that get as far as
        building a `Step`, while every turn consumes `i`. A reader of the
        artifact cannot tell whether the missing turn was a bounced finish, a
        malformed action or a dropped reply, and `len(steps)` reads as the step
        count and is short.

        THE INDEX IS NOT RENUMBERED. The gap was the only witness that a turn
        happened, so it is FILLED rather than closed: the same `i` the turn
        consumed, carrying the refusal the turn actually produced.

        ONE CALL FOR BOTH HALVES, and that is the whole design. Five sites wrote
        the history line and none wrote the step; a sixth site added later would
        have forgotten it for the same reason. Binding the record to the append
        makes the pair impossible to half-do -- the shape this file keeps
        needing, stated in its own words as one fact written in two places.

        NOT A SECOND STEP LIST and not a second reason: the observation is the
        refusal the gate itself composed, and `error_class` is the ONE name for
        the event class, `RefusedBeforeExecution`. `recovery` reads that name to
        keep a call that was never made out of the failure history, and
        `_run_terms` reads it to keep one out of the EVIDENCE history -- a
        refused turn's arguments are a proposal the harness declined, not a
        record of anything the run touched.

        `options` IS PASSED IN, NEVER RE-DERIVED HERE. MEASURED, FIELD_03 F8:
        `Step.options` landed last round and was filed on 0 of 5 refusals,
        because this constructor had no field for it -- so the record built to
        let a reader tell an exhausted refusal from one taken with routes still
        open was absent on exactly the refusals a reader looks at.
        `Step.options` states the rule this keeps: "THE SAME TUPLE, NOT A
        RESTATEMENT. Re-deriving the set here would be a second opinion about
        one fact, and the two would disagree first on the run that mattered."

        SO FOUR OF THE FIVE CALLERS STILL PASS NOTHING, AND THAT IS THE ANSWER
        RATHER THAN A GAP. One of them refuses a CALL and holds an enumerated
        route set already -- `self._ground_gate`, the allow-list that turn
        computed, which `_ground_refusal` reads to build its own prose -- and
        it hands that set straight through. The other four refuse an ANSWER:
        the gate bounced what was written and no route set was enumerated for
        them. `to_dict` omits the key when it is empty, so after this change an
        absent `options` means "none was enumerated" instead of meaning "the
        field was never wired".
        """
        history.append(
            f"[step {i}] {tool}\nthought: {thought}\nresult (REFUSED):\n{observation}"
        )
        step = Step(
            index=i, thought=thought, tool=tool,
            args={k: v for k, v in (action or {}).items()
                  if k not in ("thought", "tool")},
            observation=observation, ok=False, duration_sec=0.0,
            error_class="RefusedBeforeExecution",
            options=tuple(options or ()),
        )
        result.steps.append(step)
        # AND THE ROW, on the same beat, for the reason this docstring already
        # gives about the pair being one event. MEASURED on the live corpus at
        # `5bbed31`: 0 of 426 `steps` rows carry `errorClass`
        # `RefusedBeforeExecution`, while 27 runs hold both persisted steps and
        # a recorded finish-door refusal (40 `gate_refusals` and 9
        # `finish_bounced` between them) -- so every refusal the harness has
        # ever made is unattributable, and only 2 of the 17 checks the finish
        # door composes have an attributable firing anywhere. Nobody could tell
        # a check that is rare from one that has been dead since it was
        # written. `RefusedAsFutile` DOES appear (4 rows) because it is set
        # INSIDE the executing branch and falls through to the common record
        # below; this door `continue`s before reaching it.
        #
        # THE OBSERVATION IS ALREADY IN THE PROMPT. `history.append` above sends
        # this same text to the model on this turn and every later one, so the
        # ROW adds nothing the run was not already paying for -- established by
        # execution in `test_a_refusal_the_harness_made_is_on_the_record`, which
        # runs the identical script with this writer disabled and finds the
        # refusal in the next prompt either way.
        #
        # WHAT THE ROW DOES COST, MEASURED AND NOT ZERO: `retriever.sync_project`
        # indexes every `steps` row on the next search and `retriever._step_doc`
        # sets `source = "measured" if stdout else "llm"` -- a refusal HAS
        # stdout -- so it returns through `recall` labelled "[measured output]".
        # The text is self-describing ("FINISH REFUSED by the evidence gate")
        # so nothing is presented as established, but the label is wrong and
        # the fix is in `retriever._step_doc`, which is not this seat's file:
        # the verbatim patch is in `ledgers/BUILD_GROUND.md` and its
        # `xfail(strict=True)` acceptance test ships beside this one.
        #
        # NOT the graph node and NOT `on_step`. `_run_graph.record_agent_step`
        # would file a `tool_call` node for a call that never ran, and the
        # graph is what `partial_report` and `handoff` read to say what the run
        # DID. The missing thing measured was the step ROW.
        self._persist_step(step)
        # AND THE USER IS TOLD, which the row alone does not do. `on_step` was
        # reachable from the EXECUTING branch only, so this door -- the one the
        # harness takes when it refuses before running anything -- streamed
        # nothing: the screen went quiet while the harness was working
        # correctly, and a quiet screen reads as a hang. Structurally, two
        # places build a `Step` and only one could emit it, which is the same
        # one-fact-two-doors shape as the missing row above.
        #
        # AFTER the row and not before: `_persist_step` returning early is not
        # a reason to withhold the event, but a client that is told about a
        # step before it is filed can out-run a reload. Emission is otherwise
        # independent of persistence on purpose -- coupling "cannot file a
        # row" to "cannot tell the user" would be the same defect again.
        self._emit_step(step)
        # Same mirror the executed path keeps, same list object, for the same
        # reason: `_next_action` has no handle on `result`.
        self._steps_so_far = result.steps

    #: The finishing turns a run passes through after its last tool step.
    #:
    #: NAMED, NOT NUMBERED, because the one reader is a person: the screen
    #: shows what the harness is doing, and "gate" means something to them
    #: where a step index does not.
    _PHASES = ("planning", "tool", "grounding", "gate", "composing",
               "concluding", "report")

    def _emit_phase(self, name: str) -> None:
        """Tell the caller which finishing turn the run is in.

        THE 44 SECONDS NOBODY COULD SEE. The loop emits nothing between its
        last tool step and `workflow_completed` -- measured at 44.3 s on an
        11-step run, 35% of the whole run -- because `on_step` fires only when
        a step completes and the gate, the conclusion and the report are not
        steps. A screen cannot tell a thinking harness from a hung one, and
        this is the half of that gap a step event can never close.

        OPTIONAL AND NEVER FATAL, exactly like `_emit_step`, and asked with
        `getattr` for the reason recorded there: a loop built any way but
        `__init__` has no such attribute, and a reporting method that raises
        is worse than one that says nothing.
        """
        callback = getattr(self, "on_phase", None)
        if callback is None:
            return
        try:
            callback(name)
        except Exception:  # pragma: no cover - a callback must not kill a run
            logger.debug("on_phase callback failed", exc_info=True)

    def _emit_step(self, step: "Step") -> None:
        """Tell the caller a step happened, whichever door built it.

        EMITTED AFTER THE GROUNDING VERDICT IS STAMPED on the step: the
        streamed and persisted copies must carry the same `groundingKind` the
        in-run ledger acted on, or a later reader re-derives it from the tool
        name and gets `run_python` wrong in both directions.

        A CALLBACK MUST NOT KILL A RUN, for the same reason a row must not --
        and, like `_persist_step`, this is a method rather than four lines
        because there are two doors. It was inline in the executing branch,
        which is how a refusal before execution came to be invisible.

        `on_step` is the API route's OPTIONAL callback; every benchmark script
        and direct caller passes none, so the absent case is the common one and
        is not a failure. ASKED WITH `getattr`, for the reason `_persist_step`
        gives about `run_id` directly below: a loop built any way but
        `__init__` has no such attribute at all, and `if not self.on_step`
        raised `AttributeError` out of a method whose entire job is to let a
        failed callback pass. Four tests that never stream anything found it.
        """
        callback = getattr(self, "on_step", None)
        if callback is None:
            return
        try:
            callback(step)
        except Exception:  # pragma: no cover - a UI callback must not kill a run
            logger.exception("on_step callback failed for step %s", step.index)

    def _persist_step(self, step: "Step") -> None:
        """One `steps` row for one step, whichever door built it.

        PERSISTED AS IT HAPPENS, not at the end: the run that most needs its
        record is the one that dies before reaching the return. This is the one
        place BOTH EXECUTION PATHS AND EVERY REFUSAL pass through --
        `store.append_step` was called from `api/workflows.on_step` and from
        nowhere else until BUILDER-G1, and then from the executed-tool branch
        only, which is how `RefusedBeforeExecution` came to be 0 of 426 rows.

        One row shape, not a second writer: `store.agent_step_record` IS
        `api.workflows._loop_step_record`, and it memoises its row on the step,
        so the copy `on_step` streamed and the copy persisted here are the same
        dict with the same authorship delta.

        A ROW MUST NOT KILL A RUN, which is why the whole body is guarded and
        the failure is logged rather than raised. That was true of the call
        site this was lifted out of and is the only reason it is a method
        rather than two lines.
        """
        # ASKED, NOT ASSUMED, and asked ONCE -- because the handler below is
        # the thing that has to survive. `self.run_id` is set in `__init__`;
        # a loop built any other way has none, so reading it inside the `try`
        # raised `AttributeError` and then the `logger.exception` RE-RAISED on
        # the same missing attribute. A handler that cannot log masks the very
        # failure it exists to report, and "a row must not kill a run" stopped
        # being true for exactly the runs least able to say why.
        #
        # An empty id is not a fallback to write under: `""` is the `run_id`
        # COLUMN DEFAULT, so a row filed under it would pool with every other
        # unkeyed row -- the trap `_unchanged_since`'s caller names a few
        # hundred lines down. No key, no row.
        run_id = getattr(self, "run_id", "") or ""
        if not run_id:
            logger.debug("no run id on this loop; step %s not persisted",
                         step.index)
            return
        try:
            from app import store as _step_store

            _step_store.append_step(
                run_id, self.project_id, step.index,
                _step_store.agent_step_record(run_id, step,
                                              self.project_id, self))
        except Exception:  # pragma: no cover - a row must not kill a run
            logger.exception("could not persist step %s of run %s",
                             step.index, run_id)

    #: How much of a file's head is sampled to learn its bytes-per-character.
    #:
    #: 64 KiB, which is two pages of a small window and most of a file anywhere
    #: near the guard's threshold -- so the file this exists for is measured
    #: from mostly-body rather than from a header. Small enough that the read
    #: is a stat-and-a-bit and never the page the guard is protecting.
    _RATIO_SAMPLE_BYTES = 65_536

    def _chars_on_disk(self, path: str) -> int:
        """How many CHARACTERS a workspace file holds, or 0 when it cannot be asked.

        THE UNIT IS THE WHOLE FIX. This returned `st_size` until this round and
        the one caller compares it against a budget in CHARACTERS -- a page is
        `observation_cap`, and `workspace_tools.read_file` says the unit itself
        in its own comment: "`size` is BYTES from stat() and `content` is
        CHARACTERS". So the discriminator was the alphabet, not the size.

        MEASURED, FIELD_03 F5a, re-derived: a supplier export of 52,043
        characters in 94,809 bytes -- 1.82 bytes per character, an ordinary
        shape and not a stunt -- was refused on page zero with "paging it would
        take more than 3 reads". It takes 2. The same file in ASCII, the same
        character count, was allowed. `BUILD_UNITS` priced that over-statement
        as "the safe direction for an orders-of-magnitude test"; it is 1.8x,
        and it refuses real files before the run ever sees one.

        THE FILE IS NOT READ TO COUNT IT. That would spend the page this guard
        exists to save. A fixed head sample gives the ratio the file is
        actually written in, and `st_size` divided by that ratio is the
        estimate. No encoding, language or suffix is named anywhere: the ratio
        is measured, so a file in any script -- including one that does not
        exist yet -- is measured rather than classified.

        THE CEILING, STATED RATHER THAN DISCOVERED LATER: a file whose head is
        not representative of its body is estimated from its head, so an ASCII
        header over multibyte rows is still over-stated -- less than before,
        not never. The sample is sized so a file near the threshold is mostly
        body. A short file is sampled in full and the ratio is exact.

        NEVER RAISES, and 0 is the answer that changes nothing: a guard that
        could not stat a file falls through to the page count rather than
        refusing a read the run is entitled to. A refusal built on a failed
        stat would be the harness inventing a reason.
        """
        try:
            target = wt.resolve_in_project(self.project_id, path)
            size = target.stat().st_size
            if size <= 0:
                return 0
            with open(target, "rb") as fh:
                sample = fh.read(self._RATIO_SAMPLE_BYTES)
            # `errors="replace"` is what the reader uses, so the count here is
            # the count the reader would hand back rather than a stricter one.
            chars = len(sample.decode("utf-8", errors="replace"))
            if not chars:
                return 0
            # Bytes per character, >= 1 by construction. Rounding DOWN the
            # character estimate would be the direction that refuses more, so
            # the division is taken as it falls and the ratio is never allowed
            # below 1 -- a decoder that expanded the text is not licence to
            # refuse a file for being longer than it is on disk.
            ratio = max(1.0, len(sample) / chars)
            return int(size / ratio)
        except Exception:  # pragma: no cover - a guard must not kill a step
            return 0

    def _paging_instead_of_querying(self, path: str) -> str:
        """Refuse the Nth page of a file a script could answer in one step.

        NOT A RE-READ GUARD. `_reading_ledger` already notes when a run asks for
        bytes it was handed a moment ago, and that note is deliberately
        information and never a refusal -- paging past a cut is legitimate, and
        a rule that called it circling would stop honest work on a long
        document. This asks a different question: is the FILE one a script can
        query, and has this run now spent more of itself paging it than reading
        it would ever be worth?

        It refuses only while `run_python` is actually reachable. Naming a route
        the run cannot take would be a trap rather than a redirection.
        """
        name = str(path or "").replace("\\", "/").rsplit("/", 1)[-1]
        if not name.lower().endswith(_QUERYABLE_SUFFIXES):
            return ""
        reach = self._reachable_this_turn
        # THE GROUNDED ROUTES FIRST, and this used to name only `run_python`.
        #
        # `run_python` is the one route in this list that does NOT ground --
        # `_GROUNDING_TOOLS` says so -- and `_inspect_rows` was built because of
        # what that costs: "the agent fell to `run_python` -- eight calls in one
        # 18-step run -- printing values that then could not be cited, because a
        # figure a script prints is the model's word." So the guard refused a
        # read and pointed the run at the exact failure another tool exists to
        # prevent, and a run that complied could still not cite what it computed.
        #
        # Both named tools read every suffix this guard covers: `data_engine`
        # loads parquet/json/jsonl/csv and `_inspect_rows` carries its own
        # loader for the same set. Naming a route the run cannot take would be a
        # trap, which is why each is named only while it is reachable.
        grounded = [t for t in ("transform_data", "inspect_rows")
                    if reach is None or t in reach]
        scripted = reach is None or "run_python" in reach
        if not grounded and not scripted:
            return ""
        pages = [s for s in self._steps_so_far
                 if s.tool == "read_file" and s.ok
                 and str((s.args or {}).get("path") or "")
                 .replace("\\", "/").rsplit("/", 1)[-1] == name]
        # THE UNIT. `pages` counts CALLS; what this guard protects is the
        # CHARACTERS each call leaves in HISTORY and re-sends on every later
        # turn. Those were the same thing while a page was a fixed 6,000. They
        # stopped being the same thing when `observation_cap` became
        # window-derived and a page grew 4.8x, and the constant above was
        # calibrated before that -- its own comment names the run it was
        # measured on, at the old page size.
        #
        # MEASURED, FIELD_01 F5: three pages of one file put 85,812 characters
        # (~21,500 tokens) into a history that is re-sent every turn, the guard
        # fired correctly on the fourth, and the run died of budget one step
        # later. A second run died on TWO pages, below the threshold entirely.
        # Counting pages cannot see either, because neither is about pages.
        #
        # `_PAGES_BEFORE_A_SCRIPT` states the most this harness will ever pay
        # for one queryable file. A file that cannot be FINISHED inside that
        # many pages is therefore a route that cannot complete: the run will
        # only ever hold a fraction of it, and it is charged for that fraction
        # on every remaining turn. Saying so before the FIRST page costs the
        # run nothing; saying it after the third has already spent the budget
        # the guard exists to protect.
        #
        # BOTH SIDES DERIVED, nothing about this file or this corpus. The page
        # size is the delivery cap for THIS model window and the page count is
        # the existing constant, so the threshold moves with the cap instead of
        # being left behind by it.
        #
        # AND BOTH SIDES ARE NOW THE SAME UNIT. This compared `st_size` in
        # BYTES against a cap in CHARACTERS until FIELD_03 F5a measured what
        # that costs: an ordinary export at 1.82 bytes per character was
        # refused on page zero as needing more than three reads when it needs
        # two, and the same file in ASCII was allowed. See `_chars_on_disk` for
        # how the character count is estimated without paying for a read.
        reach = _PAGES_BEFORE_A_SCRIPT * observation_cap(self._window_tokens())
        unreadable = self._chars_on_disk(path) > reach
        if len(pages) < _PAGES_BEFORE_A_SCRIPT and not unreadable:
            return ""

        routes = []
        if "transform_data" in grounded:
            routes.append(
                "  transform_data(path, ops, output_path) — filter to the rows "
                "you mean, aggregate them, derive the figure. Its `filter` op "
                "takes the whole file at once. If this file is a table of RULES "
                "rather than of observations, use the `match_rules` op instead: "
                "an empty cell there means the rule is NOT SCOPED by that "
                "column, and `filter` reads it as a value that fails the test.")
        if "inspect_rows" in grounded:
            routes.append(
                "  inspect_rows(path, sort_by) — read the rows back in order, "
                "as a measurement you may cite.")
        if scripted:
            routes.append(
                "  run_python(code) — only for a shape neither of the above can "
                "express. A figure a script PRINTS is your word, not a "
                "measurement, so anything you compute there still has to be "
                "written to a file and read back before it can be cited.")
        if unreadable and len(pages) < _PAGES_BEFORE_A_SCRIPT:
            # AND THE TAIL IS DIFFERENT, because the page-count tail is a
            # promise this branch cannot keep. "Read it with an offset" is a
            # real route when the objection is how many pages you have taken;
            # it is a taunt when the objection is that the file has more pages
            # than the run will ever buy. `search_files` is the honest route to
            # one passage: it reads the whole file and returns only what
            # matched, in one step, at the size of the match.
            lead = (
                f"REFUSED. {name} is too large to read through this window: "
                f"paging it would take more than {_PAGES_BEFORE_A_SCRIPT} reads, "
                "which is more than this run will spend on any one file, so you "
                "would end up holding a fragment of it and paying for that "
                "fragment on every remaining turn.\n\n"
            )
            tail = (
                "\n\nIf what you need really is a specific passage rather than a "
                "computation over the whole file, find it with "
                "search_files(regex, glob) - that reads the whole file and hands "
                "back only the lines that matched."
            )
        else:
            lead = (
                f"REFUSED. This run has already read {len(pages)} pages of {name}, "
                "and the next one costs the same again.\n\n"
            )
            tail = (
                "\n\nIf what you need really is a specific passage rather than a "
                "computation over the whole file, say which passage and why in your "
                "next thought, and read it with an offset."
            )
        return (
            lead
            + f"{name} is a structured file, so ONE step can answer a question "
            "about all of it, while reading it in pieces spends the run's "
            "budget carrying fragments through every later turn.\n\n"
            + "\n".join(routes)
            + tail
        )

    def _repeat_of_an_earlier_step(
        self, tool: str, action: dict[str, Any], observation: str
    ) -> str:
        """The same call, already made, over the same evidence. WHY, or "".

        RETURNS THE SENTENCE, not a boolean, and that is not decoration. There
        are now two ways to be a repeat and they are true of different things:
        the tool said the same words, or the files under it have not moved. A
        caller holding one bit would have to pick one sentence for both, and
        "it returned exactly this" is FALSE of the second -- a `test_hypothesis`
        repeat prints a different multiplicity line. This module has already
        shipped that exact defect twice in `_reading_ledger`, once telling a run
        that 45 KB it was holding was unread. So the fact and the sentence
        describing it are computed in the same place, once.

        THE FOURTH SHAPE OF NO PROGRESS, and the only one nothing watched:
          * a step that returned nothing            -> the barren guard
          * paging a file a script could query      -> the paging guard
          * a repeated FAILING call                 -> `recovery.assess`
          * a repeated SUCCEEDING call, same result -> this
        `recovery` considers failures only, so a run could repeat an identical
        successful call until its budget ran out with no guard able to see it.

        MEASURED, BLADE `reading`: steps 10 to 21 were TWELVE consecutive
        identical `list_files` calls, every one ok=True over the same workspace
        root. The run spent 482,868 tokens and answered "I could not answer".

        BOTH HALVES ARE REQUIRED. Identical arguments alone are not a repeat --
        re-reading a file the run has just rewritten is the same call and a
        genuinely different answer, and refusing it would break the ordinary
        write-then-verify move. An identical ANSWER to an identical call is the
        thing that bought nothing.

        `recovery.fingerprint` decides what "the same call" means, because it
        already owns that question: it drops the arguments that say nothing and
        the commentary that changes every turn.

        AND THE SECOND HALF WAS ASKING THE WRONG QUESTION, MEASURED. Comparing
        observations tests whether the tool PRINTED the same bytes, which is
        not the same as whether anything it stands on moved. A tool whose
        output carries a fact about the RUN rather than about the data prints
        differently on a second identical call over identical files, and is
        therefore invisible to a byte comparison forever.

        MEASURED over the rebuilt 85-run graph corpus in `.labrynn/labrynn.db`:
        **80 successful steps were byte-identical re-executions that this guard
        did not see**, 68 of them `test_hypothesis`. Reproduced by execution:
        two identical `test_hypothesis` calls over one unchanged file differ by
        one line, because the observation carries the run's multiplicity
        denominator and the second call is itself in it (`n_tests: 1` becomes
        `n_tests: 2`). So the repeat made the observation different, which made
        it not a repeat, which licensed the next repeat -- and each one made the
        run's own correction more conservative. The guard fired correctly on
        every tool whose output is a fact about the data alone.

        SO THE RECORD IS ASKED INSTEAD. `run_graph.unchanged_since` re-hashes
        every file the earlier step read and wrote and compares against the
        content the graph recorded for that step. It is the durable answer to
        the question the observation comparison was standing in for, and it
        keeps the refusal the comment above is right about: a run that rewrote
        the file gets `False` and the call runs. `None` -- a step with no
        recorded file at either end -- falls through to the byte comparison
        this guard has always used, because silence is not a yes.
        """
        if tool in _REPORTS_ITS_OWN_REPEATS:
            return ""
        if tool == "run_python" and _run_python_reads_files_dynamically(action):
            return ""
        mine = _recovery.fingerprint(tool, action)
        for step in self._steps_so_far:
            if not getattr(step, "ok", False) or step.tool != tool:
                continue
            if _recovery.fingerprint(step.tool, step.args or {}) != mine:
                continue
            if str(step.observation or "").strip() == observation:
                return (f"{tool} was already called with these arguments at "
                        f"step {step.index} and returned exactly this, so this "
                        "step added nothing the run did not already have.")
            # Only reached when the fingerprints already matched, so the graph
            # is read on a candidate repeat and never on an ordinary step.
            #
            # `getattr`, because a caller that drives `_execute` without a run
            # id has no slice of the graph to read and must get the ordinary
            # byte comparison rather than a query scoped to the empty string --
            # which is the default `run_id` column value and would match rows
            # belonging to nothing in particular.
            run_id = getattr(self, "run_id", "")
            if run_id and _run_graph.unchanged_since(
                    self.project_id, run_id, step.index) is True:
                return (f"{tool} was already called with these arguments at "
                        f"step {step.index}, and every file that call read and "
                        "wrote still holds exactly the bytes it read and wrote "
                        "then -- checked against the run record, not assumed. "
                        "The wording below differs because this tool's output "
                        "reports on the run as well as on the data; the "
                        "measurement it is about has not changed.")
        return ""

    def _already_answered(
        self, tool: str, action: dict[str, Any]
    ) -> Optional[str]:
        """The bytes this exact call returned earlier, or ``None`` to run it.

        WHEN TWO DOORS RETURN THE SAME BYTES, THE HARNESS MAY NOT PRICE THEM
        DIFFERENTLY -- AND IT MUST NOT ASK THE MODEL TO KNOW WHICH IS WHICH.
        That is this project's own rule, and this method is the whole of it for
        one case. The two doors are: re-issue the call, which costs an
        execution; or emit `{"tool": "read_file", "path": "step-N:tool"}`, which
        costs a store read. `distill.Distilled.render` has named the cheap door,
        at the moment it is useful, in the exact JSON to emit, since 2026-09-25.

        MEASURED THREE TIMES AT ZERO. FIELD_03: 58 model turns, 7 run-units, 2
        fresh domains, 33 turns carrying a block that NAMED the call, 13
        distinct refs, every one of which resolved -- and `distill.resolve` was
        called 0 times. Wider re-scan: 0 in 348 artifact steps, 3,290 store
        `run_nodes`, 219 `steps` rows and 285 workspace evidence files. The
        route is correct, free and well-named; no model takes it. Improving the
        advertisement a fourth time is the thing this codebase has measured to
        fail, so the advertisement is untouched and the HARNESS takes the route
        instead. **A model that has never heard of a step ref gets this.**

        THE OPPORTUNITY WAS MEASURED BEFORE THIS WAS DESIGNED, because a
        capability nobody needs is not made better by forcing it. Two
        independent corpora, `scripts/benchmarks/uptake/`:

            filed run artifacts   44 run-units  286 steps   16 (5.6%)  6 runs
            store `steps` table   42 run-units  235 steps   16 (6.8%)  7 runs

        -- steps whose `recovery.fingerprint` equals that of an EARLIER
        SUCCEEDING step of the same run. ~6% of steps, ~15% of runs, agreeing
        across two corpora written by different code.

        WHAT DECIDES IT IS THE RUN GRAPH, NOT A TOOL LIST AND NOT THE BYTES.
        `run_graph.unchanged_since` re-hashes every file that call read AND
        wrote and compares against the content the graph recorded for it. Only
        `True` serves. `False` runs the call -- a run that rewrote the file has
        a real reason to look again, and write-then-verify must keep working.
        `None` runs the call too, and that is the important one: `None` is "the
        graph has nothing to say", which is the ordinary answer for a script
        whose arguments never name the paths it opens. **Silence is not a yes.**
        A tool list would have had to guess at exactly the question this
        already answers, and would have been wrong about `run_python` in both
        directions.

        IT IS THE SAME PREDICATE `_repeat_of_an_earlier_step` ALREADY TRUSTS,
        deliberately: that guard asks this question AFTER the tool has run, so
        the run pays for the execution and is then told it bought nothing. The
        only difference here is WHEN, and the byte comparison that guard also
        has is unavailable before a dispatch -- so this side is strictly the
        more conservative of the two.

        THE STORE FIRST, THE RUN'S OWN STEPS AS A FALLBACK, which is the choice
        `_next_action` already made for `distil_history` and for the same
        reason: an `AgentLoop` driven without `workflows.py`'s `on_step`
        callback has no rows, and a route that only works under one driver is
        not a route. The store answer is the durable one and wins whenever it
        has anything to say.
        """
        # NOT `read_file`, AND THE BOUNDARY IS ALREADY WRITTEN DOWN.
        # `distill.NOT_OURS` exists because that tool's handle is strictly
        # stronger than a store address: `read_file(path, offset)` is a call the
        # MODEL can emit and `_reading_ledger` prints the span it has every
        # turn. Reusing that frozenset rather than writing a second tool list is
        # the point -- two lists of "which tools does the store own" would
        # disagree the first time either gained a member.
        #
        # AND A CORPUS CASE MADE IT LOAD-BEARING. `_paging_instead_of_querying`
        # lives INSIDE the dispatch and counts pages taken SO FAR, so one
        # measured run read a file at step 4 and was correctly refused the
        # identical read at step 13 -- same call, same bytes, different point in
        # the run. Serving from the record there would have bypassed a refusal
        # whose whole value is the route it names instead. Nothing else this can
        # serve has a guard downstream of here that depends on run state.
        if not tool or tool in distill.NOT_OURS:
            return None
        if tool == "run_python" and _run_python_reads_files_dynamically(action):
            return None
        run_id = getattr(self, "run_id", "")
        if not run_id:
            return None
        mine = _recovery.fingerprint(tool, action)
        for step in self._steps_so_far:
            if not getattr(step, "ok", False) or step.tool != tool:
                continue
            if _recovery.fingerprint(step.tool, step.args or {}) != mine:
                continue
            if _run_graph.unchanged_since(
                    self.project_id, run_id, step.index) is not True:
                continue
            ref = f"step-{step.index}:{tool}"
            text = distill.resolve(run_id, ref) or str(step.observation or "")
            if not text.strip():
                continue
            # NAMED, NOT SMUGGLED. A run whose report says it profiled a file at
            # step 9 must be able to show where those bytes came from, and a
            # harness that quietly returns older bytes as if the tool had just
            # run is the provenance defect this codebase keeps finding. The
            # sentence is the fact; it is not advice and there is nothing for
            # the model to do differently.
            return (
                f"OBSERVATION {ref} — SERVED FROM THIS RUN'S RECORD, NOT RE-RUN.\n"
                f"You already made this exact {tool} call at step {step.index}. "
                "Every file it read and wrote still holds the same bytes it held "
                "then — checked against the run record, not assumed — so the "
                "answer below is the answer it would have given, and the harness "
                f"did not spend the call. Cite it as {ref}.\n\n"
                + str(text)
            )
        return None

    def _produced_something(
        self, tool: str, action: dict[str, Any], step_index: int = 0
    ) -> tuple[str, bool, Optional[str]]:
        """Run one tool, and refuse to call an empty result a success.

        A STEP THAT RETURNS NOTHING IS NOT A STEP THAT WORKED. `read_file`
        returned `("", True, None)` when a read landed past the end of a file,
        and that blank was reported to the model as a successful observation.

        MEASURED, DABstep 1753: eleven consecutive such reads, steps 9 to 19,
        every one ok=True and empty. The run died at 674,443 of 702,000 tokens
        having answered nothing. Three guards were in place and none could fire:
        the circling guard keys on `fingerprint(tool, args)`, so eleven
        different paths are eleven different calls; the grounding gate asks
        whether the run ever grounded, and it had, at step 0; and step success
        asks whether the tool threw. Nothing asked whether the step produced
        anything.

        HERE, NOT IN THIRTY BRANCHES. `_dispatch` has one return per tool and a
        guard in each is thirty chances to forget one. `_execute` is the single
        funnel every tool passes through -- subagents included, since they are
        handed this method -- so the rule lives where all of them route.

        THE FIRST BLANK IS NOT A FAILURE. An empty file is a real fact and a run
        may legitimately meet one; what it may not do is meet eleven in silence.
        So every blank is replaced by a sentence saying what came back, and only
        a RUN of them fails -- the model gets told what happened before it gets
        stopped. More steps do not hurt this product; confidently spending a
        budget on nothing does.
        """
        misfire = _wrong_tools_argument(tool, action)
        if misfire:
            # BEFORE `_dispatch`, not after. The defect is that running it
            # SUCCEEDS: every argument falls back to its default and the model
            # is handed a result that answers a question it did not ask. There
            # is no observation here worth keeping, so the call does not happen.
            self._barren_steps = 0
            return misfire, False, "WrongArgument"

        # THE RUN'S FLOW LEDGER IS LIVE ONLY WHILE A TOOL IS.
        #
        # `transform_data` and `train_model` reach it through a ContextVar
        # (`flow_inspector.run_ledger`), and a var set once and never put back
        # is read by whatever runs on that thread NEXT: measured, a plain
        # `transform_dataset` after `run` returned appended to the finished
        # run's record, and a second loop that had not started would have
        # written into the first one's.
        #
        # HERE because this is the single funnel every tool passes through,
        # subagents included -- and because `self.state` is already THIS
        # THREAD's, a detached subagent's handoffs land in the detached ledger
        # without this site having to know a detachment happened.
        #
        # AND A CALL WHOSE ANSWER THIS RUN ALREADY HOLDS IS NOT MADE AGAIN.
        # `_already_answered` returns the persisted observation when the run
        # graph proves nothing the earlier call stood on has moved. Everything
        # below this line is untouched by it -- the repeat guard still sees the
        # step, the barren counter still counts it, and the evidence admitted
        # from the observation is admitted under THIS step's ref, exactly as if
        # the tool had run. What does not happen twice is the execution and the
        # second set of side effects it would have written: a duplicate ledger
        # row about one measurement, and a multiplicity denominator that counts
        # a re-run as a new test -- which `_repeat_of_an_earlier_step` already
        # documents as a defect it could see and not prevent.
        #
        # THE SCOPE IS ENTERED EITHER WAY, and that is not decoration: `run_scope`
        # is what makes the flow ledger THIS run's, and a step that quietly ran
        # outside it is the defect `test_the_real_run_scopes_itself` exists for.
        # A served step is still a step of this run; it just does not dispatch.
        with _fi.run_scope(self.state.flow):
            served = self._already_answered(tool, action)
            if served is not None:
                observation, ok, error_class = served, True, None
            else:
                observation, ok, error_class = self._dispatch(tool, action, step_index)
        if not ok:
            # A failure is content, and `recovery` already owns repetition of
            # failures. Counting it here would refuse a step that engine is
            # mid-way through handling, and tell the model two things about one
            # problem.
            self._barren_steps = 0
            return observation, ok, error_class

        said = str(observation or "").strip()
        repeat = self._repeat_of_an_earlier_step(tool, action, said)
        if said and not repeat:
            self._barren_steps = 0
            return observation, ok, error_class

        self._barren_steps += 1
        asked = ", ".join(f"{k}={v!r}"[:60] for k, v in
                          _recovery.meaningful_args(action).items()) or "no arguments"
        if said:
            # PRODUCED NOTHING **NEW** — a different sentence from produced
            # nothing, and saying the wrong one would be a lie about what just
            # happened. The content is KEPT: the model is told the answer is the
            # one it already has, not deprived of it.
            said = f"{repeat}\n\n{said}"
        else:
            said = (f"{tool} returned nothing at all -- no content, no error. "
                    f"It was called with {asked}. An empty result usually means "
                    "the thing asked for is not there: a byte offset past the "
                    "end of the file, a path that exists but holds nothing, or "
                    "a filter that matched no rows.")
        if self._barren_steps < _MAX_BARREN_STEPS:
            return said, True, None
        return (
            f"{said}\n\nThat is {self._barren_steps} steps in a row that produced "
            "nothing. Repeating this shape of call is spending the run's budget "
            "without learning anything, so it is refused here. Change what you "
            "are asking for, not just where you are asking it.",
            False, "ProducedNothing",
        )

    def _profiled_columns(self) -> list[str]:
        """Column names this workspace ALREADY holds, for `objective.parse`.

        The project's stored `datasetProfile`, which is where
        `workspace_state._dataset_lines` reads the same names from — one
        reading of "what columns exist here", not a second. They ANNOTATE the
        extraction and do not constrain it, so an empty list (a fresh project,
        an unprofiled file, an unreadable store) costs the contract nothing.
        """
        try:
            from app import store

            profile = (store.get_project(self.project_id) or {}).get("datasetProfile")
            frames = profile if isinstance(profile, list) else [profile]
            names: list[str] = []
            for frame in frames:
                if not isinstance(frame, dict):
                    continue
                for column in (frame.get("columns") or frame.get("schema") or []):
                    name = str(column.get("name", column)
                               if isinstance(column, dict) else column)
                    if name and name not in names:
                        names.append(name)
            return names
        except Exception:  # pragma: no cover - annotation is never worth the run
            logger.debug("could not read the profiled columns", exc_info=True)
            return []

    def _prior_asks(self) -> list[str]:
        """What this PROJECT was asked before, oldest first, for `parse`.

        The state was already durable and nothing read it: `store.create_run`
        files every run's objective against its project, and a project is the
        conversation. Reading it HERE rather than taking it from a caller is
        what makes the continuity reach every entry point -- the chat route,
        the scripts that drive `AgentLoop` directly, a resumed run -- instead
        of the one branch of the one route that stitches a transcript today.

        `plrun-` rows are a pipeline REPLAY, not something a user asked, and
        `latest_run` already excludes them for the same reason. This run's own
        row is excluded by id, and `continuity_context` drops any ask equal to
        the current one, so neither bookkeeping nor a resume can quote this ask
        back to the extractor as its own context.

        An empty list is the ordinary case on a fresh project and costs the
        contract exactly what it costs today: `parse` renders no context block
        at all, and the call is byte-identical to the one this line replaced.
        """
        try:
            from app import store

            rows = store.project_runs(self.project_id, limit=12)
            asks = [
                str(row.get("objective") or "")
                for row in rows
                if row.get("id") != self.run_id
                and not str(row.get("id") or "").startswith("plrun-")
            ]
            asks.reverse()  # `project_runs` is newest first; `parse` reads oldest first
            return asks
        except Exception:  # pragma: no cover - continuity is never worth the run
            logger.debug("could not read the project's earlier asks", exc_info=True)
            return []

    def _cited_observations(self, gate: Optional[dict[str, Any]]) -> list[str]:
        """The observation TEXT behind every ref the ANSWER points at.

        For `objective.check`'s arithmetic half: it computes min/max/sum/mean
        over the table the answer rests on, and tests whether that table could
        have been SELECTED from its source rather than computed. The only
        question this method answers is WHICH observation that is.

        TWO CARRIERS, IN PRIORITY ORDER, AND NO THIRD. A declared binding
        (`finish_with_claims`) names the ref the model says a figure answers;
        the gate's `supporting_ref` names the observation the harness matched a
        grounded numeric claim against. Both are refs the ANSWER points at.
        They are unioned, not short-circuited, so the order decides sequence in
        the list and never inclusion.

        THERE IS DELIBERATELY NO "just use the run's last observations"
        FALLBACK, although `objective.check`'s own docstring names one as a
        third route. Standing Order 2: the comment is the specification and
        this one is wrong, measured twice. D3 measured the fallback at one
        firing over 212 real runs and the firing was FALSE -- a correct answer
        matched against the `max` of a `distinctCount` column inside a dataset
        PROFILE, metadata the answer never rested on. BUILD_CITED §3
        re-measures it over 268 triples: the ceiling regime the fallback
        approximates puts violations on correct answers, and the ref-resolved
        regime puts none. No ref, no arithmetic: `objective.check` then reports
        UNCHECKED and says the observation was missing, which is the honest
        status and cannot cry wolf.

        AND THE FALLBACK GOT WORSE TODAY, not better. `observation_cap` gives
        7,040 tokens at a 32k window against 28,835 at 131k, so "the last
        observations" on a small-window model is a TRUNCATED table -- and a
        table missing its tail has a different min, max, sum and mean from the
        one the run actually saw. A route that guessed the table would now also
        be guessing at a fragment of it.

        COVERAGE, so nobody reads a zero as a bug: 14 of 268 recorded runs
        carry a `supporting_ref` that resolves to observation text (5.2%), and
        no recorded run carries a declared binding at all. A CATEGORY answer
        produces no numeric claim, so it produces no ref. **This returns an
        empty list on most runs and that is correct**, not a failure to wire.
        """
        refs: list[str] = []
        for raw in self._cites:
            ref = str((raw or {}).get("ref") or "").strip()
            if ref and ref not in refs:
                refs.append(ref)
        for verdict in ((gate or {}).get("verdicts") or []):
            ref = str((verdict or {}).get("supporting_ref") or "").strip()
            if ref and ref not in refs:
                refs.append(ref)
        out: list[str] = []
        for ref in refs:
            try:
                # EVERY observation at that address, not `by_ref`'s FIRST one,
                # and that is a measured bug fix rather than a preference.
                # `EvidenceLedger.by_ref` returns the first item whose
                # `ref_for` matches, and one step files more than one: a real
                # run in the store records `step-8:inspect_rows` TWICE -- a
                # 53-character "this file has columns aci, total_fee" blurb
                # and, behind it, the six-row table the answer actually rests
                # on. `by_ref` hands over the blurb, the arithmetic finds no
                # column in it, and the slot reports UNCHECKED on the one run
                # in the corpus where the citation was perfect. Resolving the
                # WHOLE address costs a loop over a list the caller already
                # holds and is still strictly ref-resolved -- nothing enters
                # this list that the answer did not point at.
                found = [e for e in self.ledger.items
                         if self.ledger.ref_for(e) == ref]
            except Exception:  # pragma: no cover - a finding is never worth the run
                logger.debug("could not resolve %r for the objective check", ref,
                             exc_info=True)
                continue
            for evidence in found:
                content = str(getattr(evidence, "content", "") or "")
                if content and content not in out:
                    out.append(content)
        return out

    def _source_profiles(self) -> list[str]:
        """The measured profiles of the FILES this run read, as text.

        For `objective.check`'s elementhood half: a dataset profile states, per
        column, five sample values plus a min and a max -- literal values the
        column really takes -- and that is how the check knows what grain the
        source is written at. A table whose values are written FINER than the
        source column ever is holds no value that column can hold, so it was
        computed rather than selected from.

        SELECTED BY KIND, NOT BY REF, and that is the difference from
        `_cited_observations`. A cited observation is one the ANSWER points at;
        a profile is background the answer does not cite and does not need to.
        Handing in a profile cannot produce the coincidence that no-fallback
        rule exists to stop -- `objective._grain` reads a profile's per-column
        row and nothing else, never a value, never a figure the answer could
        match against.

        THE ONE TRAP, MEASURED. A run's DERIVED tables are filed under
        `DATASET_PROFILE` too -- `transform_data` records its output that way.
        They are harmless here because `_grain` ignores any table that is not a
        `columns[n]{name,type,sampleValues,...}` block, and
        `test_a_derived_table_handed_in_as_a_source_teaches_nothing` pins that
        in two domains. Filtering them out here as well would be a second
        guard on the same fact, in the file that cannot test it.
        """
        out: list[str] = []
        for evidence in self.ledger.items:
            if getattr(evidence, "kind", None) is not EvidenceKind.DATASET_PROFILE:
                continue
            content = str(getattr(evidence, "content", "") or "")
            if content and content not in out:
                out.append(content)
        return out

    def _run_terms(self, steps: Iterable["Step"]) -> list[str]:
        """Every string the RUN actually touched, for `objective.check`.

        STRUCTURED ARGUMENTS COUNT, and until this round they did not. The
        filter was `isinstance(value, (str, int, float))`, which silently
        discarded every list and dict -- and a structured argument is exactly
        where a run puts the column it grouped by, the field it filtered on and
        the aggregation it applied. So the check was asked "did the run go near
        this field" while being handed a list the field had been deleted from,
        and it answered no. See `_argument_terms` for the flattening and for
        the measured count.

        THE COVERAGE HALF IS ONLY AS STRONG AS THIS LIST, which is why
        `BUILD_OBJECTIVE.md` §8 asks the first wiring round to report it. Three
        sources, and each answers a different half of "did the run go near the
        field the question restricted it to":

          * **step arguments** -- the paths, columns, expressions and values the
            model actually passed;
          * **tool names** -- so `group by` reaching `transform_data` is visible
            as an operation and not only as its arguments;
          * and **NOT `ledger.known_columns()`**, which was the third source
            until this round. TOUCHED IS NOT MEASURED, and that source made the
            two the same word.

        WHY THE THIRD SOURCE WENT. It was added so a profile would not read as
        an absence, and it made a profile read as a PRESENCE: `known_columns()`
        is fed by `add_profile`, by `inspect_rows`'s `fileColumns` and by a
        delegated run's vocabulary, and every one of those registers EVERY
        COLUMN OF A FILE -- `inspect_rows` says so in its own comment, which
        takes `fileColumns` over `columns` precisely so a narrowed request does
        not narrow the universe. So opening a file cleared the coverage slot
        for every column in it, and a run that measured one column reported as
        having honoured a contract about six others.

        MEASURED, over every recorded run-unit that filed a parsed contract --
        40 units, 314 slots, on a corpus PINNED at 2026-09-25 11:21 because it
        moves: one artifact was rewritten by a live re-run at 11:17 while this
        was being measured, and the first pass's numbers were one flip larger
        for that reason alone. Contract and answer held fixed, only the term
        bag varying:

            satisfied -> VIOLATED     5   every one stopped early or off-target
            satisfied -> unchecked    3
            unchanged               306

        On the 21 run-units that FINISHED AND ANSWERED, three slots move and
        exactly ONE becomes VIOLATED: the run FIELD_02 C1 is about -- a correct
        contract, a run that t-tested two other columns over every row,
        certified at confidence 1.0. **Nothing correct was newly accused**,
        which was the ship condition. The other two become UNCHECKED, which is
        a miss and not an accusation.

        THE NARROWER RULE WAS PRICED AND IS A NO-OP, which is why this is a
        deletion rather than a filter. Splitting the ledger's columns by
        recording site over 53 run-units: `transform_data` -- the only site
        that means "this run OPERATED on the column" -- contributed 20 column
        entries and the run had already named ALL TWENTY in a step argument.
        Every one of the 414 entries the arguments did not carry came from
        `profile_dataset` (405) or `inspect_rows` (9), and both of those are
        catalogues of a file. There is no measurement source here to keep.

        WHAT STILL CARRIES A COLUMN THE ARGUMENTS MISS: `_check_coverage`
        consults the ANSWER as well for a `subject`, so a run that measured a
        column and reported it is still satisfied by having reported it. That
        is the protection this deletion leans on, and it is the right one --
        naming the column in the answer is a claim about it; appearing in a
        file the run opened is not.

        AND NOT A TURN THAT NEVER REACHED A TOOL, which is the same lesson
        arriving through the other door in the round after this one closed the
        first. MEASURED, FIELD_03 F7: `_refused_turn` files a `Step` whose
        `args` are the action the harness REFUSED, and for a bounced answer
        that action is the draft answer itself. So a finish the evidence gate
        threw away came back through this bag and SATISFIED the very coverage
        slots it was thrown away over -- two VIOLATED became SATISFIED on a run
        that measured neither field, on the tree that had just deleted
        `known_columns()` for exactly this reason. A false PRESENCE, from the
        answer side.

        A REFUSED TURN'S ARGUMENTS ARE A PROPOSAL, NOT A RECORD. No tool
        received them, no observation came back, and they are therefore
        neither of the two things this list collects -- what the run asked a
        TOOL for, and what the run REPORTED. The shipped answer is already
        consulted, separately and deliberately, by `_check_coverage`'s answer
        pool; a draft that never became the answer is not the answer.

        `recovery.NOT_RUN` IS THE NAME, AND IT IS ALREADY WRITTEN. It is the
        one name this codebase has for a call that was never made, and
        `_refused_turn` says why it exists -- "`recovery` reads that name to
        keep a call that was never made out of the failure history". This reads
        the same name to keep it out of the EVIDENCE history. No tool-name
        list: a filter keyed on which tool was refused would be the branch
        `BUILD_TOUCHED` refused to write, and would miss the next tool whose
        arguments are the model's own prose.

        MEASURED ON THE PINNED SNAPSHOT, and the ship condition was fixed
        before the numbers were seen -- zero satisfied->VIOLATED on any run
        that finished and answered. 43 run-units filed a parsed contract, 337
        slots, contract and answer held fixed and only the bag varying:

            NOT_RUN (both classes)        12 steps dropped   0 slots move
            RefusedBeforeExecution alone   8 steps dropped   0 slots move

        **Zero, on all 43 units and on all 21 that finished and answered.** The
        wider arm ships because it is one existing constant rather than a new
        one, and it costs nothing the narrower one does not. Dropping terms can
        only turn SATISFIED into VIOLATED or UNCHECKED, so this direction is
        the one that could cry wolf; measured, on this corpus, it does not.

        AN EMPTY LIST IS SAFE AND SAYS SO: every coverage slot then reports
        UNCHECKED and `violations()` is empty, so a run this cannot assemble
        terms for degrades to the shape checks rather than to false alarms.
        """
        terms: list[str] = []
        for step in steps or ():
            if str(getattr(step, "error_class", "") or "") in _recovery.NOT_RUN:
                continue
            terms.append(str(getattr(step, "tool", "")))
            for value in (getattr(step, "args", None) or {}).values():
                terms.extend(_argument_terms(value))
        return [t for t in terms if t]

    def _declared_bindings(self, answer: str) -> Optional[dict[str, Any]]:
        """What the model said each figure answers, and what the harness found.

        REPORTS, BLOCKS NOTHING, and that is not caution -- it is the measured
        position. BUILDER-Y2 scored this run's own coverage at 0.60 and named
        the right slots for partly the wrong reason: a contract spells the
        subject the way the QUESTION does and the data spells it the way the
        COLUMN does, so an abbreviation reads as an absence. A relevance gate
        wired to a veto would refuse a correct answer over a synonym. The rate
        comes first; the gate comes after somebody holds the rate.

        THREE TIERS, AND THE THIRD IS THE LOAD-BEARING ONE:

          * ``grounded``     -- the harness re-read the cited observation and it
            carries that value, by `text_carries`, which is the judge's own
            pair of predicates rather than a third copy of them.
          * ``slotDeclared`` -- the MODEL asserts this value answers this slot.
            An assertion, recorded as one.
          * ``slotVerified`` -- always None. Nothing here can confirm it, and
            `objective.check` already settled how an unexaminable slot is
            reported: UNCHECKED, first-class, never folded into satisfied.

        `slotInContract` is a DIAGNOSTIC and is not the third tier wearing a
        different name. It says only that the run's objective contract names a
        field this slot's words reach -- through `objective._phrase_covered`,
        the looser predicate, which is the one that survives an abbreviation.
        It is None when no contract was filed, which is every run until the
        contract's first seam is wired, and None is the honest answer there.

        Returns None where nothing was declared. That is a different fact from
        an empty declaration: `finish` declares nothing because it cannot, and
        `finish_with_claims` with no cites cannot be emitted at all -- `cites`
        is in REQUIRED_ARGS.
        """
        if not self._cites and not self._unanswered_slots:
            return None
        contract = getattr(self, "_objective_contract", None)
        fields = tuple(getattr(contract, "fields", ()) or ()) if (
            contract is not None and getattr(contract, "parsed", False)) else ()
        from app.engines.objective import _phrase_covered

        declared_slots: list[str] = []
        rows: list[dict[str, Any]] = []
        for raw in self._cites:
            slot = str(raw.get("slot") or "").strip()
            ref = str(raw.get("ref") or "").strip()
            value = str(raw.get("value") or "").strip()
            evidence = self.ledger.by_ref(ref)
            notes: list[str] = []
            if not ref:
                notes.append("no ref: nothing to re-read")
            elif evidence is None:
                notes.append(f"ref {ref!r} resolves to no recorded observation")
            elif not evidence.can_ground:
                # NOT the same finding as "your number is not in there", and
                # `evidence_carries` deliberately does not conflate them: one
                # says the citation is misaddressed, the other says the source
                # grounds nothing. They lead a reader to different fixes.
                notes.append(
                    f"cited a {evidence.kind.value} observation, which grounds nothing")
            if slot and slot in self._unanswered_slots:
                notes.append(
                    f"slot {slot!r} is cited AND listed unanswered")
            if value and answer and not text_carries(answer, value):
                # A binding to a figure the prose never states is decoration:
                # the reader sees one number and the record carries another.
                notes.append("value does not appear in the answer text")
            if slot:
                declared_slots.append(slot)
            rows.append({
                "slot": slot,
                "ref": ref,
                "value": value,
                "refResolved": evidence is not None,
                "evidenceKind": evidence.kind.value if evidence is not None else None,
                "grounded": bool(
                    evidence is not None and value
                    and text_carries(evidence.content, value)),
                "slotDeclared": bool(slot),
                "slotVerified": None,
                "slotInContract": (
                    None if not fields else _phrase_covered(slot, fields)),
                "notes": notes,
            })
        return {
            "cites": rows,
            "unansweredSlots": list(self._unanswered_slots),
            # The contract's own fields that no cite reached. A DIAGNOSTIC, by
            # the same rule as `slotInContract`: None where no contract was
            # filed, because "nothing was uncited" and "nothing was checkable"
            # are different answers and only one of them is true.
            "uncitedContractFields": None if not fields else [
                f for f in fields if not _phrase_covered(f, declared_slots)
            ],
            "groundedCount": sum(1 for r in rows if r["grounded"]),
            "citeCount": len(rows),
        }

    def _dispatch(
        self, tool: str, action: dict[str, Any], step_index: int = 0
    ) -> tuple[str, bool, Optional[str]]:
        """Run one tool. Returns (observation, ok, error_class).

        Called only by `_execute`, which stages whatever this writes to
        `self.ledger` — do not call it directly, or a tool's measurements enter
        the run's evidence without anything having asked who wrote the file.
        """
        pid = self.project_id
        try:
            if tool == "list_files":
                out = wt.list_files(pid, str(action.get("pattern") or "**/*"))
                files = [
                    str(f.get("path") or "")
                    for f in (out.get("files") or [])
                    if f.get("path")
                ]
                inventory_parts = [
                    f"pattern={out.get('pattern') or '**/*'}",
                    *(f"file={path}" for path in files),
                ]
                if out.get("matchedNothing"):
                    inventory_parts.append("matchedNothing=true")
                    inventory_parts.append(f"projectFileCount={out.get('projectFileCount', 0)}")
                elif not files:
                    inventory_parts.append("workspaceEmpty=true")
                self.ledger.add(Evidence(
                    EvidenceKind.WORKSPACE_INVENTORY,
                    " ".join(inventory_parts),
                    ref_id=f"step-{step_index}:list_files",
                    meta={
                        "pattern": out.get("pattern"),
                        "files": files,
                        "matchedNothing": bool(out.get("matchedNothing")),
                        "projectFileCount": out.get("projectFileCount"),
                    },
                ))
                body = _obs(out)
                if out.get("matchedNothing"):
                    # AN EMPTY LIST IS NOT AN EMPTY WORKSPACE. A run that reads
                    # `count: 0` as "there is nothing here" re-acquires and
                    # re-derives everything, and every derived file is then
                    # model-authored and grounds nothing. Measured: 39 steps and
                    # no evidence, from one trailing space in a glob.
                    body += (
                        f"\n\nNOTHING MATCHED THAT PATTERN, but this project holds "
                        f"{out['projectFileCount']} file(s) — the workspace is NOT empty. "
                        'Emit {"tool": "list_files", "path": null, "pattern": "**/*"} to '
                        "see all of them before concluding anything is missing."
                    )
                return body, True, None

            if tool == "design_pipeline":
                from app.engines import pipeline_design
                from app.engines.pipeline_graph import GraphError as _GraphError

                try:
                    out = pipeline_design.apply(
                        pid,
                        str(action.get("action") or "show"),
                        kind=action.get("kind"),
                        title=action.get("title"),
                        capability=action.get("capability"),
                        args=pairs_to_mapping(action.get("args")) or {},
                        needs=action.get("needs") or [],
                        credentials=action.get("credentials") or [],
                        node_id=action.get("node_id"),
                        first=action.get("first"),
                        source=action.get("source"),
                        target=action.get("target"),
                        claim=action.get("claim"),
                        verdict=action.get("verdict"),
                        objective=action.get("objective"),
                        name=action.get("name"),
                        note=action.get("thought"),
                    )
                except _GraphError as e:
                    # A design refusal is a normal conversational turn ("you
                    # cannot start with a model"), not a failure to report as a
                    # broken tool — the message is written to be relayed.
                    return str(e), False, "InvalidArguments"
                return out[:MAX_OBSERVATION_CHARS], True, None

            if tool == "search_files":
                # `regex` ONLY. This read `action.get("regex") or
                # action.get("pattern")`, and `pattern` appears in no signature,
                # no schema description and no test -- it is `list_files`' GLOB.
                # Three DABstep calls succeeded on it while five failed sending
                # `query`, which is the flat-bag guessing `_ALWAYS_PRECISE` now
                # closes: the branch states `required: ["regex"]`, so a payload
                # without one is refused inside the same step's repair turn
                # instead of feeding a glob to a regex engine.
                regex = str(action.get("regex") or "")
                if not regex.strip():
                    return "search_files needs 'regex'.", False, "InvalidArguments"
                # MEASURED, DABstep 1753: `search_files(regex=..., path=<a data
                # file>)` meant "search THIS file"; the harness scanned `**/*` and
                # reported success. A path IS a file-scoped glob, so it is honoured
                # AND SAID. NOT OFFERED, deliberately -- see `_tolerated`.
                glob = str(action.get("glob") or "").strip()
                path = _tolerated(action, "path")
                note = ""
                if path and not glob:
                    glob = path
                    note = (
                        f"\nNOTE: searched only {path!r}. `search_files` scopes with "
                        "`glob`, not `path` — your `path` was read as the glob. Send "
                        "`glob` next time; a glob can name one file or many."
                    )
                elif path and glob and path != glob:
                    # Two different scopes in one call. Picking either is a guess
                    # about which the caller meant, and a wrong guess here is a
                    # confident answer about the wrong files.
                    return (
                        f"search_files got both `glob`={glob!r} and `path`={path!r}, "
                        "which name different scopes. Send `glob` alone — it can be "
                        "one file ('docs/notes.md') or many ('**/*.md').",
                        False,
                        "InvalidArguments",
                    )
                out = wt.search_files(pid, regex, glob=glob or "**/*")
                return _obs(out) + note, True, None

            if tool == "read_file":
                try:
                    offset = int(action.get("offset") or 0)
                except (TypeError, ValueError):
                    # A junk offset must not lose the read. Reading from the
                    # start is what the model would have got anyway, and the
                    # cut marker will name the offset that works.
                    offset = 0
                raw = str(action.get("path") or "")
                step_ref = raw.strip()
                if re.match(r"^step-\d+:[A-Za-z_][A-Za-z0-9_]*$", step_ref):
                    text = distill.resolve(self.run_id, step_ref)
                    if text:
                        return (
                            f"OBSERVATION {step_ref}\n"
                            "This is persisted evidence fetched from the run store. If you use "
                            f"a figure from it, cite {step_ref}.\n\n"
                            + str(text)
                        ), True, None
                    # A REF THAT DOES NOT RESOLVE MAY STILL BE A FILE, and this
                    # branch used to decide it was neither. `step-3:x` is a
                    # legal filename, so a workspace holding one had it made
                    # unreadable by a pattern that exists to recognise
                    # CITATIONS -- a path argument turned into a refusal by the
                    # shape of its own name, with the bytes sitting on disk the
                    # whole time. Disk is asked BEFORE the refusal is printed:
                    # a real file falls through to the ordinary read below, and
                    # only a name that is neither a ref nor a file gets the
                    # sentence saying where refs come from.
                    try:
                        on_disk = wt.resolve_in_project(pid, step_ref).is_file()
                    except Exception:
                        on_disk = False
                    if not on_disk:
                        return (
                            f"read_file could not resolve step ref {step_ref!r} in this "
                            "run's persisted step store, and no file of that name exists "
                            "here. Use a ref printed in the current handoff, distilled "
                            "block or gate citation.",
                            False,
                            "InvalidArguments",
                        )
                path, repaired, found_offset = _repaired_path(pid, raw)
                # PAGING A QUERYABLE FILE IS THE WRONG TOOL, and the refusal
                # goes here rather than after the read so the run does not pay
                # for the page it is being told not to take.
                paging = self._paging_instead_of_querying(path)
                if paging:
                    return paging, False, "PagingInsteadOfQuerying"
                if found_offset is not None and not action.get("offset"):
                    offset = found_offset
                # FETCH WHAT WILL BE DELIVERED. `MAX_READ_BYTES` is 200,000 and
                # the model is handed `observation_cap(window)` of it --
                # MEASURED, FIELD_01 F5: every page read 200,045 characters off
                # disk, delivered 28,604 and advanced the offset by 28,604, so
                # 86% of every fetch was read, held and thrown away. The
                # DELIVERED bytes are identical either way: the reader appends
                # its own truncation marker past the cap, `delivered` cuts
                # before it, and the cut marker still names the exact next
                # offset. What changes is only what was never needed.
                out = wt.read_file(pid, path, offset=offset,
                                   max_bytes=observation_cap(self._window_tokens()))
                body = (out.get("content") or out.get("note") or "")
                if repaired:
                    # SAY WHAT WAS REPAIRED. Silently accepting a malformed
                    # argument teaches nothing and hides a real defect; the read
                    # still happens because losing a step to FileNotFoundError
                    # teaches nothing either.
                    body = (f"[read the file named at the start of that path. The "
                            f"argument also carried {raw[len(path):].strip()[:90]!r}, "
                            f"which is not part of a filename — `path` takes the file "
                            f"and `offset` takes an integer, as separate fields.]\n"
                            + body)
                return body, True, None

            if tool == "write_file":
                path = str(action.get("path") or "")
                body = str(action.get("content") or "")
                refusal = _export_lane_refusal(path, body)
                if refusal:
                    return refusal, False, "InvalidArguments"
                out = wt.write_file(pid, path, body)
                return _obs(out), True, None

            if tool == "edit_file":
                path = str(action.get("path") or "")
                # The text being ADDED. An edit that assembles a program across
                # several small edits is not caught here — it is caught at
                # `/download`, which now reads the finished file's contents.
                new_text = str(action.get("new_string") or "")
                refusal = _export_lane_refusal(path, new_text)
                if refusal:
                    return refusal, False, "InvalidArguments"
                out = wt.edit_file(
                    pid, path,
                    str(action.get("old_string") or ""), new_text,
                )
                return _obs(out), True, None

            if tool == "run_python":
                code = str(action.get("code") or "")
                if not code.strip():
                    return "run_python requires 'code'.", False, "InvalidArguments"
                # project_id is what puts the child in THIS project's directory.
                # Without it every run_python ran with cwd = the shared
                # workspace root: it could read and write another project's
                # files, and a script written with write_file could not be
                # opened by its own relative path.
                res = self.registry.invoke(
                    "sandbox_execute_python", code=code, project_id=pid,
                )
                body = (
                    f"exit_ok={res.get('success')}  "
                    f"duration={res.get('duration_sec')}s  peak_ram={res.get('peak_ram_mb')}MB\n"
                    f"--- stdout ---\n{(res.get('stdout') or '').strip()}\n"
                )
                if not res.get("success"):
                    stderr = (res.get("stderr") or "").strip()
                    body += f"--- stderr ---\n{stderr}\n"
                    remedy = _sandbox_remedy(stderr, code)
                    if remedy:
                        # The traceback says WHAT broke; this says what to do
                        # about it. A model that has to infer the quoting rule
                        # from `ValueError: Invalid format specifier` spends
                        # another step guessing, and the step it lost was the
                        # one publishing a measurement it had already computed.
                        body += f"--- how to fix it ---\n{remedy}\n"

                # A GUARD REFUSAL SURVIVES A SWALLOWED EXCEPTION.
                #
                # The block above appends stderr only on a NON-ZERO exit, so a
                # script that tripped a sandbox guard, CAUGHT the PermissionError
                # and exited 0 reported the attempt to nobody — under a sandbox
                # docstring promising "an attempt is on the run record even when
                # the script swallows the exception". `security_events` was
                # parsed, attached and serialized, and grep found no consumer
                # anywhere in app/. This is the consumer.
                #
                # Unconditional, deliberately: the whole point is the case where
                # the script succeeded. The same one-liner is still owed to
                # `orchestrator` and `fragment_runtime`, which drop stderr on a
                # zero exit the same way.
                body += "".join(
                    f"--- sandbox refused ---\n{_event}\n"
                    for _event in (res.get("security_events") or [])
                )

                # A test run here spends the same false-discovery budget as one
                # run through test_hypothesis, but produces no p-value this
                # process can read, so it cannot enter the BH denominator. It is
                # recorded and reported instead — an FDR figure that quietly
                # ignores half the tests is worse than no figure at all.
                hits = len(_UNCOUNTED_TEST_CALL_RE.findall(code))
                if hits and res.get("success"):
                    self.uncounted_tests.append({
                        "source": "run_python",
                        "step": step_index,
                        "detected_call_sites": hits,
                        "counted_in_denominator": False,
                        "detail": (
                            f"{hits} statistical call site(s) in this script. This is a LOWER "
                            "BOUND: a call in a loop, or .corr() over a frame, is many tests. "
                            "No p-value is recoverable from stdout, so none entered the "
                            "multiple-comparisons denominator."
                        ),
                    })
                    body += (
                        f"\nNOTE: {hits} statistical call site(s) detected in this script. They "
                        "are NOT in the multiple-comparisons denominator, because no p-value "
                        "from them is machine-readable here. Use test_hypothesis for anything "
                        "you intend to report as significant.\n"
                    )
                # A script traceback used to carry errorClass=None while every
                # other failure carried a class, so the one failure the agent
                # hits most was the one no consumer could branch on.
                ok = bool(res.get("success"))
                return body[:MAX_OBSERVATION_CHARS], ok, None if ok else "ExecutionFailed"

            if tool == "profile_dataset":
                from app import store as _store

                path = str(action.get("path") or "")
                out = self.registry.invoke("dataset_profile", file_path=str(wt.resolve_in_project(pid, path)))
                # NOTHING IS RECORDED FROM A FILE THE HARNESS WILL REFUSE. The
                # observation is still returned in full — the run may read its
                # own working file and reason about it — but its columns do not
                # join the entity universe and its shape does not become a fact
                # about the data.
                _record = self._may_record(path)
                if _record:
                    self.ledger.add_profile(out)
                # The columns, and the file they came from, into the dependency
                # graph. A project with three uploads and a join has columns
                # whose provenance differs, and "which source is this number
                # standing on" is unanswerable without the source node.
                if _record:
                    self.graphs.observe_tool("profile_dataset", out, step=step_index,
                                             dataset=path or self.dataset_path or "")
                # The profiler's own target guess names the thing the graph is
                # read AGAINST. Without a target, `drivers_of` has nothing to
                # rank towards and the graph is an undirected pile of pairs.
                # `targetCandidate` — MEASURED against `dataset_profile`'s own
                # output, not guessed. Three plausible spellings were tried
                # here first and none of them was the real one, which produced
                # a graph with no target and therefore no ranking at all.
                _guess = out.get("targetCandidate")
                if _record and isinstance(_guess, str) and _guess:
                    # GATED WITH THE REST. A target names what the whole graph is
                    # read against, so taking it from a file the harness refused
                    # is the most consequential of these writes, not the least:
                    # every later ranking is oriented towards a column that only
                    # exists because a script invented it.
                    self.graphs.set_target(_guess, basis=f"step-{step_index}:profile_dataset")
                # STORE it, not just ledger it. `affordances._ordering` reads the
                # STORED profile — it is what decides between "these rows are
                # ordered in time, here is the column" and "nothing here knows
                # this file's shape; profile_dataset settles it". Without this
                # line the second one came back on every subsequent turn no
                # matter how many times the agent obeyed it, which is a block
                # instructing the model to do something it has already done.
                #
                # Guarded: the profile is already measured, already in the
                # ledger and already on its way back to the model. A store that
                # will not open is a reason for the next turn to be told less,
                # never a reason to report this measurement as FAILED.
                try:
                    _store.upsert_project(pid, dataset_profile=out)
                except Exception:
                    logger.debug("could not store the dataset profile", exc_info=True)
                # Said once, HERE, where the file enters the run: whether these
                # rows are ordered decides which tests are valid on them, and a
                # constraint stated up front costs nothing while a refusal
                # discovered three turns later costs a turn and reads as the
                # harness changing its mind.
                from app.engines import dataset_nature as _dn

                nature = _dn.describe(wt.resolve_in_project(pid, path))
                # A COLUMN OF LISTS CHANGES WHAT CODE IS VALID AGAINST IT.
                #
                # MEASURED, DABstep 1273/1305: `fees.json` holds lists in three
                # columns, and five scripts in a row treated them as scalars —
                # `unhashable type: 'list'` from a groupby, `'list' object has
                # no attribute 'items'` — until the step budget ran out. The
                # profile now NAMES those columns; this says what to do with
                # them, because knowing a cell holds a list and knowing that
                # `==` will not match inside it are different things.
                #
                # Appended only when such a column exists, so it costs nothing
                # on the ordinary file that has none.
                nested = [
                    str(c.get("name") if isinstance(c, dict) else getattr(c, "name", ""))
                    for c in (out.get("columns") or [])
                    if (c.get("type") if isinstance(c, dict)
                        else getattr(c, "type", "")) == "nested"
                ]
                note = ""
                if nested:
                    note = (
                        "\n\nCOLLECTION COLUMNS: " + ", ".join(repr(n) for n in nested)
                        + " hold a LIST in each cell, not a value. `==`, `groupby`, "
                        "`merge` and `nunique` all fail or silently match nothing on "
                        "them. To select rows whose list CONTAINS x use "
                        "`df[df[col].apply(lambda v: x in (v or []))]`; to get one row "
                        "per element use `df.explode(col)` first. An EMPTY list is "
                        "usually 'applies to all', not 'applies to none' — check the "
                        "documentation before treating it as a filter."
                    )
                # RESERVED FOR, NOT APPENDED AND HOPED FOR.
                #
                # The profile JSON was clipped to the full budget and the blocks
                # after it added on, so on a wide file the JSON consumed
                # everything and the notes were cut off — exactly the run that
                # needs them, since a 1000-row 12-column profile is where the
                # collection columns live. `_ground_sandbox_result` learned this
                # already; the same arithmetic belongs here.
                tail = "\n\n" + nature.as_prompt_block() + note
                room = max(0, MAX_OBSERVATION_CHARS - len(tail))
                body = _obs(out)[:room]
                return (body + tail)[:MAX_OBSERVATION_CHARS], True, None

            if tool == "rank_signals":
                path = str(action.get("path") or "")
                target = str(action.get("target") or "")
                result = self.registry.invoke(
                    "investigation_rank_signals",
                    dataset_path=str(wt.resolve_in_project(pid, path)),
                    target=target,
                )
                out = result.get("signals") or []
                status = result.get("status")
                if out:
                    # A ranking exists now, so superlative claims become checkable.
                    self.ledger.add(Evidence(
                        kind=EvidenceKind.STATISTICAL_TEST,
                        content=json.dumps(out, default=str),
                        ref_id="rank_signals",
                        meta={"ranking": True, "ranked_features": [s.get("feature") for s in out]},
                    ))
                note = self._count_ranked_associations(out, target, step_index)
                # The old code appended `or "[] (no measurable association)"` to
                # a json.dumps — which is "[]", a TRUTHY string, so the `or`
                # branch was unreachable and the model saw a bare [] for four
                # different facts, one of which was "your target is a typo".
                body = (
                    f"STATUS: {status} — {result.get('detail')}\n"
                    + _obs(out)
                    + note
                )
                # A missing target / unreadable file is a bad ARGUMENT, not an
                # empty result: reporting it as ok=True is how the agent
                # concluded there was no signal in data it never read.
                ok = status in ("ok", "no_association")
                return (
                    body[:MAX_OBSERVATION_CHARS], ok,
                    None if ok else "InvalidArguments",
                )

            if tool == "transform_data":
                path = str(action.get("path") or "")
                ops = action.get("ops")
                if not isinstance(ops, list) or not ops:
                    return (
                        "transform_data needs a non-empty 'ops' list, e.g. "
                        "[{'op':'dedupe'},{'op':'impute','columns':['age'],'strategy':'median'}].",
                        False, "InvalidArguments",
                    )
                output_path = str(action.get("output_path") or "") or None
                out = self.registry.invoke(
                    "data_transform",
                    dataset_path=str(wt.resolve_in_project(pid, path)),
                    ops=ops,
                    output_path=output_path,
                    # THE SAME ROOT `path` WAS RESOLVED AGAINST, one line above.
                    # Without it `output_path` lands beside the SOURCE, so a
                    # model that spells both arguments the same way -- the only
                    # sane assumption -- gets `data/data/x.csv`. See
                    # `data_engine.transform_dataset`.
                    #
                    # ONLY FOR EXPLICIT OUTPUTS. When the model omits
                    # `output_path`, `data_engine`'s default is "beside the
                    # input file"; overriding that to the workspace root writes
                    # `boxes__transformed.csv` outside `data/`, after which a
                    # later tool naturally tries `data/boxes__transformed.csv`
                    # and misses a file the harness itself just created.
                    output_root=str(wt.project_root(pid)) if output_path else None,
                )
                # SAY WHAT TO CALL IT NEXT TIME.
                #
                # `outputPath` is absolute, and every tool in this loop takes a
                # workspace-relative path — absolute ones are refused by
                # containment and never leave the API anyway. So the agent read
                # `C:\...\workspace\proj\data\supplier_spend.csv`, could not use
                # it, guessed `supplier_spend.csv`, and got "dataset path does
                # not exist" because the file was written beside its source in
                # `data/`. Measured: that one guess broke three of eight runs in
                # a single batch (08A, 08B, 09B), each of them then thrashing on
                # a file it had just successfully created.
                #
                # The tool that writes a file is the only thing that knows where
                # it went. Telling the caller is its job.
                out = dict(out)
                out["readBackAs"] = _relative_to_workspace(pid, out.get("outputPath"))

                # AND THE FILE IS REPORTED AS PRODUCED, which the line above
                # does not do: `readBackAs` tells the MODEL where the file went,
                # `Step.produced` tells the RUN RECORD that a file exists at
                # all. `run_graph.record_agent_step` reads `produced` to file
                # the artifact node, so without this a written file has no node,
                # no `produced_by` edge, and no reader -- `handoff._files_written`
                # and every artifact panel go looking and find nothing.
                #
                # MEASURED, FIELD_09, and it cost the user's actual deliverable:
                # a `transform_data` step computed the exact table the ask
                # demanded, wrote it to disk (75 bytes, still there after a
                # restart), and filed `filesWritten: None`. The figures were
                # correct to the digit and nothing could find the file.
                # `run_python` and `fetch_source` both report; this branch was
                # the one tool that writes a file and said nothing.
                #
                # REPORTED, NOT GUESSED: the path comes from the tool's own
                # `outputPath`, not from the step's arguments -- `output_path`
                # is optional and `data_engine` picks the destination when it is
                # absent, so the arguments do not know where the file went.
                if out.get("readBackAs"):
                    self._step_produced.append(out["readBackAs"])

                # THE INSPECTOR'S VERDICT ON THE SEAMS BETWEEN THE OPS.
                #
                # `operations` already reports rows either side of every op, so
                # a row collapse has always been visible. It records neither the
                # column set nor the dtypes, so an op that retypes a column
                # leaves every number in that log identical -- and the changed
                # number surfaces later as a moved coefficient nobody can
                # attribute. See `app/engines/flow_inspector.py`.
                #
                # A HALTING VIOLATION FAILS THE STEP, and that is deliberate
                # even though the file was written: `transform_data` grounds
                # evidence (see `_GROUNDING_TOOLS`), and a reshape whose effect
                # on the data the harness cannot explain must not be the thing
                # an answer stands on. The message says the output exists and
                # where it is, because reporting failure while a file sits on
                # disk unmentioned is how a run comes to re-derive it twice.
                #
                # Only HALTING violations stop the step. A "note" -- including
                # "this check could not run" -- is carried in the result for a
                # reader to see and costs the run nothing. A checker that
                # interrupts on every surprise is one somebody switches off.
                _flow_report = out.get("flow") or {}
                _halting = [v for v in _flow_report.get("violations", [])
                            if v.get("severity") == "halt"]
                if _halting:
                    _where = out.get("readBackAs") or out.get("outputPath") or "the output"
                    return (
                        "The transformation ran and its output is at "
                        f"{_where}, but the harness could not explain what "
                        "happened to the data at "
                        f"{len(_halting)} of its {len(_flow_report.get('handoffs', []))} "
                        "step(s):\n"
                        + "\n".join(f"  - op {v['seq']} ({v['where']}): {v['why']}"
                                    for v in _halting)
                        + "\n\nThis is not an argument error — the ops were valid "
                        "and they ran. It is that the data changed in a way the "
                        "operation does not account for, so a figure read off "
                        "this result would be reporting the change rather than "
                        "the finding. Either correct the operation, or state in "
                        "your next step why the change is the one you intended.",
                        False, "FlowInspection",
                    )

                # A SECOND OPINION WHERE A PREDICATE CANNOT HAVE ONE.
                #
                # The harness dispatches this; it does not advise the model to.
                # Four ways of TELLING a model to take a grounded route here
                # were measured and all four were ignored, by models five times
                # apart in size — the same finding as the sensitivity probe
                # below, and the reason that probe runs rather than being
                # suggested.
                #
                # THE GATE IS DELIBERATELY NARROW, because a subagent costs real
                # tokens:
                #   - a HALT already returned above, so the run is looping back
                #     and does not need a second voice to say so;
                #   - no escalations means the deterministic layer both LOOKED
                #     and was satisfied, which is a stronger statement than a
                #     model's impression.
                # What is left is exactly the case this earns its cost on: the
                # data was reshaped in a way the checks could not judge, or
                # could not see at all, and blind-and-satisfied is the state
                # every silent-failure in this codebase has come out of.
                _escalate = _flow_report.get("escalations") or []
                # NOT WHILE ALREADY DETACHED. `_dispatch` runs inside
                # `_detached_evidence` for a subagent's own tools and for a
                # provenance-refused step, and the flow subagent HAS
                # `transform_data` -- so a review could dispatch a review, 8
                # steps wide at every level. `REFUSED_TO_SUBAGENTS` does not
                # stop it: that refuses the `delegate` TOOL, and this dispatch
                # is harness-driven and never passes through tool-name refusal.
                # Measured before this guard: 12 levels deep and still going.
                if _escalate and getattr(self._tls, "state", None) is None:
                    try:
                        from app.engines import flow_inspector as _fi

                        # DETACHED, like every other subagent. Without this the
                        # reviewer's `profile_dataset` landed in the PARENT'S
                        # ledger -- measured, +2 entries and has_grounding
                        # flipped True -- which is verbatim the collapse
                        # `_detached_evidence` exists to prevent: a summary
                        # grounding the claim it was written to support. This
                        # was the only `_subagent.run` call site in the file
                        # that was not wrapped.
                        with self._detached_evidence() as _detached:
                            _review = _subagent.run(
                                "flow",
                                _fi.review_brief(_flow_report, self._objective),
                                project_id=pid, execute=self._execute, llm=self.llm,
                                budget=self.budget, registry=self.registry,
                                step_index=step_index,
                                context=f"The dataset is at {out.get('readBackAs') or path}.",
                            )
                        # Same crossing as the `delegate` worker: the review's
                        # measurements stay detached, its authorship does not.
                        self._adopt_provenance(_detached)
                        # Its tests still count against multiplicity: they were
                        # spent, whoever spent them.
                        self._declare_subagent_tests("flow", step_index, _detached)
                    except Exception:  # pragma: no cover - never break a transform
                        _review = None
                    # `verdicts[0]` is "suspect", which is ALSO what an
                    # unfinished or model-less run reports — so a review that
                    # never happened is reported as unresolved, never as
                    # approval. An inspector whose silence reads as a pass is
                    # the `(leakage or {}).get(...)` failure with a budget.
                    if _review is not None and getattr(_review, "verdict", None):
                        out["flowReview"] = {
                            "verdict": _review.verdict,
                            "summary": _review.summary,
                        }

                # LABRYNN TESTS ITS OWN ANSWER, rather than advising the model to.
                #
                # The run made a modelling choice -- a filter tested a column
                # where some rows hold NO VALUE -- and the figure it produced
                # was going to be filed as grounded because the arithmetic
                # replays. Replayable means the sum can be repeated; it says
                # nothing about whether the choice behind it was right.
                #
                # So the harness runs the other reading and reports BOTH. Four
                # ways of TELLING a model to use `match_rules` here were
                # measured and all four were ignored, by models five times apart
                # in size. A second number is not advice: it is an experiment,
                # and the run has to say which reading it meant.
                #
                # NOTHING IS DECIDED. Picking the alternative silently would
                # replace the run's unexamined choice with the harness's own.
                try:
                    from app.engines.data_engine import sensitivity

                    probe = sensitivity(
                        str(wt.resolve_in_project(pid, path)), ops)
                except Exception:  # pragma: no cover - never break a transform
                    probe = {"ran": False}
                if probe.get("ran") and probe.get("result") != out.get("result"):
                    out["sensitivity"] = {
                        "choice": (
                            f"rows with no value in {probe['columns']} were "
                            "EXCLUDED by your filter"),
                        "underTheOtherReading": probe.get("result"),
                        "note": (
                            "Labrynn re-ran your own op list with those rows "
                            "kept, because an empty cell can mean 'not scoped "
                            "by this column' rather than 'fails this test'. The "
                            "two readings give DIFFERENT answers, so your result "
                            "rests on a choice nothing has settled. Say which "
                            "one you mean and why -- an answer that does not is "
                            "not grounded, it is picked."),
                    }
                    # ON THE RECORD, not only in this observation. The probe put
                    # the other reading on screen five steps before the finish;
                    # measured on DABstep 1273, the run answered from the
                    # contested one anyway. A choice nothing settled is a finish
                    # condition, exactly as a total-vs-rate clash is.
                    self._sensitivity_clashes.append({
                        "columns": list(probe.get("columns") or []),
                        "mine": out.get("result"),
                        "other": probe.get("result"),
                    })
                # THE DERIVED COLUMNS JOIN THE ENTITY UNIVERSE.
                #
                # `EvidenceLedger.known_columns()` was fed by `add_profile` and
                # by nothing else, so a column this run CREATED did not exist as
                # far as the gate was concerned. Measured on alpha task 05A:
                # seventeen blocking verdicts, every one of them
                # "no column named 'hosp_per_100k' exists in the attached
                # dataset" — about columns `derive` had just produced and
                # `inspect_rows` had just read back. The run was filed
                # UNCERTIFIED for citing its own work.
                #
                # That defeats the whole point of a grounding transform: naming
                # the column you derived is the only way to report it, and the
                # gate refused the name. Recorded here rather than inside the
                # capability because the ledger belongs to the run, not to the
                # tool.
                derived = [str(c) for c in (out.get("columns") or [])]
                if derived:
                    self.ledger.add(Evidence(
                        kind=EvidenceKind.DATASET_PROFILE,
                        content=(f"{out['readBackAs']} has columns: "
                                 + ", ".join(derived)),
                        ref_id=f"step-{step_index}:transform_data",
                        # WHAT THIS TRANSFORM DID, not only what it produced.
                        #
                        # THE STORE AND THE EVIDENCE FILE DISAGREED IN RICHNESS,
                        # AND THE EVIDENCE FILE IS WHAT A CHECKER READS.
                        # `run_nodes.attrs` in the store carries the op log; this
                        # item carried `{columns, derivedFrom}`, so **a filter
                        # that halved the data and a `derive` that added a column
                        # were the same artifact row**. A ROADMAP entry claimed
                        # "every `transform_data` records its ops" — true of the
                        # store, false here, which is how a zero measured off this
                        # file can be a zero of instrumentation rather than of
                        # the class. See `ledgers/BUILD_COHORT.md` §4.
                        #
                        # OP KINDS ONLY, NEVER THE QUERY STRING, AND THIS IS A
                        # GATE 1 CONSTRAINT RATHER THAN A STYLE ONE. A filter
                        # query is the user's own column names and cell values
                        # ("region == 'panda_nuts'"), and an evidence item is on
                        # a path that reaches a persisted artifact and can reach
                        # a model. `OP_NAMES` is a closed vocabulary of eleven
                        # verbs the harness owns; `detail` and the raw `args`
                        # beside it in the log are not, and are not taken.
                        #
                        # READ OFF `out["operations"]`, WHICH IS WHAT RAN, not
                        # off `action["ops"]`, which is what was ASKED FOR. The
                        # two differ whenever an op is dropped or rewritten, and
                        # an instrument that records the request is measuring the
                        # model, not the harness.
                        #
                        # `rowsIn` / `rowsOut` ARE THE PRODUCER'S OWN SPELLING
                        # (`data_engine.transform_dataset` returns both) rather
                        # than a `rowCount` retyped here. Deliberate twice over:
                        # a second name for one fact is this project's dominant
                        # defect class, and `rowCount` on a DATASET_PROFILE is
                        # the ONE meta key `_measured_scalars` admits to the
                        # derivation-operand pool — so spelling it that way would
                        # have moved the gate in a round whose whole contract is
                        # that the gate does not move. See BUILD_WIRESTAT §3.
                        meta={"columns": derived, "derivedFrom": path,
                              "rowsIn": out.get("rowsIn"),
                              "rowsOut": out.get("rowsOut"),
                              "ops": [str(o.get("op")) for o in
                                      (out.get("operations") or [])
                                      if isinstance(o, dict) and o.get("op")]},
                    ))
                # A GROUPED AGGREGATE IS A RANKING OVER CANDIDATES, and until
                # this line the harness would compute one and then refuse to let
                # the answer name the largest group.
                #
                # `_judge_superlative` grounds on `meta["ranking"]`, whose only
                # producer was `rank_signals` — and `rank_signals` ranks FEATURES
                # by association with a `target` column, which is not the shape of
                # "which merchant charges the most". So the commonest question
                # there is had no grounded route at all: the applicable tool did
                # not ground and the grounding tool did not apply. That is the
                # refusal machinery declining an answerable question, which costs
                # the product its honesty claim from the other side.
                #
                # An aggregate WITH a `by` puts one row per surviving group in one
                # table, every group measured the same way — the thing the judge's
                # own reason asks for ("only the tested candidate can be
                # described, not its rank among untested ones"). Two or more
                # groups: one group is not an order. `by == []` is the whole-frame
                # scalar (see `_unwrap_whole_frame`) and is NOT a ranking.
                #
                # "EVERY CANDIDATE" MEANS EVERY ROW IN THE FILE, so a call that
                # SELECTED rows away is not ranking the population.
                #
                # MEASURED: ops=[filter merchant in [A,B], aggregate by merchant]
                # over a 4-merchant frame whose true maximum is C certified
                # "Merchant B has the highest fee of any merchant" — a false
                # superlative over two of four candidates. The old ceiling note
                # here said the scope was the model's problem because
                # `rowsBefore` is in the observation; it is not, because the
                # SENTENCE is what the judge sees, and "the highest X" is a claim
                # about everything.
                #
                # `selecting_ops` ASKS THE VERBS, not the row counts, and the
                # difference is the whole fix — see its note in `data_engine`.
                # Row-count arithmetic (`rowsBefore < rowsIn` against the last
                # aggregate) was tried first and was wrong in both directions:
                # it refused a two-stage roll-up and a dedupe, which drop
                # nothing, and it passed both `[aggregate, filter]` — same
                # filter, moved one position later — and `[filter, outer join,
                # aggregate]`, where the join put the count back.
                #
                # The test is ROWS SELECTED, not candidates dropped: filtering to
                # one year keeps every merchant and still changes what was
                # measured about each from "its fee" to "its 2023 fee", which is
                # not what an unscoped superlative says.
                #
                # `rank_signals` needs no such check: there the caller names the
                # candidate set in the call, so the scope is the caller's.
                _selected = _selecting_ops(out.get("operations") or [])
                _grouped = next(
                    (s for s in reversed(out.get("operations") or [])
                     if s.get("op") == "aggregate"
                     and isinstance(s.get("detail"), dict)
                     and (s["detail"].get("by") or [])
                     and int(s.get("rowsAfter") or 0) >= 2),
                    None,
                )
                # AND IT HAS TO BE THE TABLE THAT WAS WRITTEN. The scan takes
                # the LAST grouped aggregate, which on `[aggregate by merchant,
                # aggregate]` is not the final op: the file on disk held one row
                # and no merchant column, while the evidence sentence said it
                # "holds one row per merchant — 4 group(s)". Evidence that
                # describes a file nobody wrote is worse than no evidence.
                if _grouped and (
                    int(_grouped["rowsAfter"]) != int(out.get("rowsOut") or 0)
                    or not set(_grouped["detail"]["by"]) <= set(out.get("columns") or [])
                ):
                    _grouped = None
                if _grouped and not _selected:
                    _by = [str(c) for c in _grouped["detail"]["by"]]
                    self.ledger.add(Evidence(
                        kind=EvidenceKind.DATASET_PROFILE,
                        content=(
                            f"{out['readBackAs']} holds one row per "
                            + "/".join(_by)
                            + f" — {int(_grouped['rowsAfter'])} group(s), each measured by "
                            + ", ".join(
                                f"{k}={v}" for k, v in
                                (_grouped["detail"].get("agg") or {}).items()
                            )
                            + ", so the order over these candidates is recorded"
                        ),
                        ref_id=f"step-{step_index}:transform_data:ranking",
                        meta={
                            "ranking": True, "columns": _by,
                            # WHO IS IN THE TABLE AND WHO WON IT. `_judge_superlative`
                            # read neither, so a ranking BY COUNTRY licensed every
                            # merchant superlative in the run, and a ranking whose
                            # top group is C certified "merchant A is the highest"
                            # — A being the minimum. Both figures were already in
                            # hand here; only the recording was missing.
                            **_ranking_labels(
                                out.get("result"), _by,
                                _grouped["detail"].get("agg") or {},
                            ),
                        },
                    ))
                out["note"] = (
                    f"Wrote {out['readBackAs']!r}. Pass THAT to path/dataset_path in later "
                    "steps — an absolute path is refused."
                )
                if _grouped and _selected:
                    # The exit, next to the refusal. A subset ranking is a real
                    # answer to a SCOPED question; what it cannot do is certify
                    # "the highest of any X", and the model can only know that
                    # from here.
                    #
                    # It names the OPS, because the previous wording ("the rows
                    # that survived the earlier op(s)") was printed over
                    # pipelines that had dropped nothing and told the model to
                    # remove ops that were not there.
                    #
                    # ponytail: ceiling, and the reason this exit is worth
                    # printing rather than special-casing. A filter that drops
                    # NULLS is the honest clean, and it is refused here like any
                    # other selection. MEASURED on a 40-row frame with two null
                    # fees: `[filter "fee == fee", aggregate by merchant]` is
                    # refused, and the exit this note offers — the same call
                    # without the filter — produces the IDENTICAL table
                    # (A 10.0, B 11.0, C 90.0, D 12.0; a groupby mean skips NaN
                    # by itself) and earns the stamp. So the cost is one
                    # re-run, not a lost answer. Upgrade path: let `filter`
                    # report whether the rows it removed had a value in the
                    # aggregated column at all.
                    out["note"] += (
                        f" This table orders {int(_grouped['rowsAfter'])} group(s) over the "
                        f"rows left by {', '.join(sorted(set(_selected)))}, not all "
                        f"{int(out.get('rowsIn') or 0)} in the file, so it is NOT recorded as "
                        "a ranking: 'the highest of any ...' is a claim about all of them and "
                        "will be refused. Aggregate WITHOUT those row-selecting ops to earn "
                        "that sentence, or say which subset the figure is over. Summarising "
                        "ops — a second aggregate, a pivot, a resample, a dedupe — keep every "
                        "candidate and do not cost you the ranking."
                    )
                # A TOTAL AND A RATE ARE DIFFERENT QUESTIONS, and they have
                # different answers whenever the groups are different sizes.
                #
                # MEASURED, DABstep task 49: the run had 2,955 fraud in 29,760 NL
                # transactions and 2,493 in 22,976 BE ones, ranked by the total,
                # and answered NL. The expected answer is BE, which leads on
                # fraud PER TRANSACTION. Both numbers were in hand.
                #
                # LED WITH, not left in the JSON. `rate_disagreements` already
                # lands in `operations[].detail`, nested two levels down in a
                # body that is truncated at MAX_OBSERVATION_CHARS — present in
                # the way a thing is present when nobody reads it, which is the
                # defect this whole line exists to answer.
                # `detail` is whatever the op returned, and not every op returns
                # a dict — `derive` returns a string, so `(detail or {}).get(...)`
                # raised AttributeError and turned every derive into a failed
                # step. Second time today an op's free-form `detail` has been
                # read as a mapping; the shape has to be checked, not assumed.
                clashes = [
                    d for step in out.get("operations", [])
                    if isinstance(step.get("detail"), dict)
                    for d in step["detail"].get("rate_disagreements") or []
                ]
                self._rate_clashes.extend(clashes)
                # TRUNCATION CUTS FROM THE END, so what the run cannot continue
                # without goes at the FRONT.
                #
                # `transform_dataset` puts `result` first for exactly this
                # reason, and then this branch appended `readBackAs` and `note`
                # — the path back to the file it just wrote — at the BACK, where
                # a long `operations` or a wide result evicts them first. The
                # run then guesses the filename, which broke 08A, 08B and 09B.
                # `data_engine.RESULT_PREVIEW_CHARS` bounds the preview; this
                # bounds what a bound cannot reach, because `operations` and the
                # column list have no cap of their own.
                #
                # Ordered by what a NEXT step needs: the figure, where the rows
                # went, how to say it, how many there were. `operations` and the
                # column list are the record of what happened and are the right
                # things to lose when something has to go.
                _head = ("result", "resultNote", "readBackAs", "note",
                         "outputPath", "rowsOut")
                out = {**{k: out[k] for k in _head if k in out},
                       **{k: v for k, v in out.items() if k not in _head}}
                body = _obs(out)
                if clashes:
                    lead = "\n".join(
                        ["TOTAL vs RATE — these disagree, so the question decides the answer:"]
                        + [f"  {c['note']}" for c in clashes]
                        + [""]
                    )
                    body = lead + body[:max(0, MAX_OBSERVATION_CHARS - len(lead))]
                return body[:MAX_OBSERVATION_CHARS], True, None

            if tool == "train_model":
                # A TRAINED MODEL PERSISTS, so the user has to have asked for it.
                # The same rule as pipeline promotion and for the same measured
                # reason: artifacts nobody requested fill the shelves the product
                # uses to show what it produced.
                #
                # Gated HERE and deliberately NOT inside `capabilities._train_model`
                # or `pipeline_engine`: a stored pipeline replaying `model_train`
                # is the user's own consent from the moment they saved it, and
                # gating the replay would refuse "design once, run repeatedly".
                _d = consent.gate(
                    consent.KIND_MODEL, self.understanding,
                    subject="the cross-validated comparison is in this run's results",
                )
                if not _d.granted:
                    return _d.offer, False, "NotRequested"
                path = str(action.get("path") or "")
                out = self.registry.invoke(
                    "model_train",
                    dataset_path=str(wt.resolve_in_project(pid, path)),
                    target=str(action.get("target") or "") or None,
                    project_id=pid,
                    run_id=self.run_id,
                    # Omitted, the capability picks the family the data qualifies
                    # for. Named, the user gets the family they asked for -- or
                    # the measured reason it was declined, which is the whole
                    # point of the catalogue reporting declines.
                    family=str(action.get("family") or "") or None,
                )
                # `_d` is the gate that authorised this model. It is handed on
                # rather than discarded, so the stored row records WHY it exists.
                self._save_trained_models(out, decision=_d, step_index=step_index)
                # The out-of-sample record, kept for the adjudicator. It is
                # produced here and nowhere else, so a hypothesis tested LATER
                # in the same run is judged against it; one tested earlier is
                # not, which is the honest ordering.
                wf = out.get("walkForward") or {}
                if wf.get("ran") and out.get("target"):
                    self._walk_forward[str(out["target"])] = dict(wf)
                return _obs(out)[:MAX_OBSERVATION_CHARS], True, None


            if tool == "record_hypothesis":
                hypothesis = str(action.get("hypothesis") or "").strip()
                raw_falsifier = action.get("falsifier")
                raw_falsifiers = action.get("falsifiers")
                falsifier = _falsifier_text(raw_falsifier or raw_falsifiers)
                falsifiers = (
                    raw_falsifiers
                    or _falsifier_structure(raw_falsifier)
                    or falsifier
                )
                feature = str(action.get("feature") or "").strip()
                if not hypothesis or not falsifier:
                    return (
                        "record_hypothesis needs both 'hypothesis' and 'falsifier'. "
                        "A claim with no falsifier is not a hypothesis.",
                        False, "InvalidArguments",
                    )
                base_key = feature or f"h{len(self.registered) + 1}"
                target = str(action.get("target") or "").strip()
                key = base_key
                prior_for_key = self.registered.get(key) or {}
                if prior_for_key and target and str(prior_for_key.get("target") or "") != target:
                    key = f"{base_key}->{target}"
                # The hypothesis as a node, so a verdict has something to
                # attach to and `why()` has a middle to walk through.
                self.graphs.observe_hypothesis(hypothesis, step=step_index)
                # Stored as a STRUCTURE, not as prose. The falsifier used to be
                # a string the harness printed back at the model and never
                # compared to anything; `Hypothesis` carries the claimed
                # direction, the effect measure the claim is about, the controls
                # it says the effect survives, and the falsifier as
                # {statistic, comparator, threshold} — every one of which is
                # needed before a result can be judged rather than displayed.
                structured = _hypothesis_from({
                    "claim": hypothesis,
                    "feature": feature,
                    "target": target,
                    "direction": action.get("direction"),
                    "effect_measure": action.get("effect_measure"),
                    "controls": action.get("controls") or [],
                    "stratify_by": action.get("stratify_by"),
                    "falsifiers": falsifiers,
                    "registered_at_step": step_index,
                    "id": key,
                })
                # MERGE, never overwrite. Re-registering the same key used to
                # replace the record wholesale, which erased any adjudication
                # already standing against it: register, get REFUTED, register
                # the same claim again, and the run reports SUPPORTED with no
                # trace that the first verdict happened. That is p-hacking the
                # harness performs on the user's behalf, so the prior history
                # travels onto the new structure and the earliest blocking
                # verdict keeps standing.
                prior = self.registered.get(key) or {}
                prior_structured = prior.get("structured")
                if structured is not None and prior_structured is not None:
                    carried = list(getattr(prior_structured, "history", []) or [])
                    if carried:
                        structured.history = carried + list(structured.history or [])
                self.registered[key] = {
                    "hypothesis": hypothesis, "falsifier": falsifier,
                    "feature": feature, "target": target,
                    # A re-registration does not un-test the claim.
                    "tested": bool(prior.get("tested")),
                    # The ordering is the whole check. See __init__. The FIRST
                    # registration is the one that counts — re-registering after
                    # seeing a result must not backdate the claim.
                    "registered_at_step": prior.get("registered_at_step", step_index),
                    "source": "model",
                    "structured": structured, "key": key,
                }
                already = self.first_test_step.get(feature) if feature else None
                lines = [
                    f"Recorded under '{key}' at step {step_index}.",
                    f"  hypothesis:   {hypothesis}",
                    f"  falsified if: {falsifier}",
                ]
                if structured is not None:
                    lines.append(
                        "  as a structure:  direction="
                        f"{structured.direction.value}  effect_measure="
                        f"{structured.effect_measure.value}"
                        + (f"  controls={structured.controls}" if structured.controls else "")
                        + (f"  stratify_by={structured.stratify_by}" if structured.stratify_by else "")
                    )
                    if structured.falsifiers:
                        lines.append(
                            "  checkable conditions: "
                            + "; ".join(f.describe() for f in structured.falsifiers)
                        )
                    else:
                        lines.append(
                            "  NO CHECKABLE CONDITION could be read from that falsifier. It "
                            "will be displayed, not evaluated. Re-record with `falsifiers`: "
                            "[{\"statistic\":\"odds_ratio\",\"comparator\":\"<=\","
                            "\"threshold\":1.0}] if you want a real verdict."
                        )
                if already is not None:
                    # Say it here, not only at the next test: the model should
                    # not learn at report time that its "prediction" was a story.
                    lines.append(
                        f"NOT PRE-REGISTERED: '{feature}' was already tested at step {already}, "
                        f"before this was recorded at step {step_index}. This is a post-hoc "
                        "statement and will be reported as one. Re-testing will not change that."
                    )
                else:
                    lines.append(
                        "This is on the record BEFORE any test of it. Run test_hypothesis next."
                    )
                return "\n".join(lines), True, None

            if tool == "test_hypothesis":
                from app.engines.verification_engine import (
                    anova_diagnostics, pearson_diagnostics,
                )
                import pandas as _pd

                path = str(action.get("path") or "")
                feature = str(action.get("feature") or "")
                target = str(action.get("target") or "")
                controls = [
                    str(c).strip() for c in (action.get("controls") or []) if str(c).strip()
                ]
                stratify_by = str(action.get("stratify_by") or "").strip() or None
                if not feature or not target:
                    return "test_hypothesis needs 'feature' and 'target'.", False, "InvalidArguments"

                df = _pd.read_csv(wt.resolve_in_project(pid, path))
                wanted = [feature, target] + controls + ([stratify_by] if stratify_by else [])
                missing = [c for c in wanted if c not in df.columns]
                if missing:
                    return (
                        f"{missing} is not a column. Available: "
                        f"{list(df.columns)}", False, "InvalidArguments",
                    )
                # THE EXACT REGISTRATION IF THERE IS ONE, ELSE THE FEATURE'S.
                #
                # `_lookup_registration(feature, target=...)` answers "which
                # registration is this test ADJUDICATING", which is right for
                # the verdict path that also calls it. It is the wrong question
                # here: this guard exists to catch a test whose target
                # CONTRADICTS the registration, and a lookup filtered by target
                # can only ever return one whose target already matches. So
                # from `0d6a76e` the mismatch branch was unreachable for every
                # registration that names its feature -- measured: with
                # `tickets -> churn_binary` on the record, a test of
                # `tickets -> churn` got `pre=None`, no refusal, and the model
                # was then told only that its controls were collinear. A run
                # with two problems hears about one, fixes that one, and ships
                # the other: here it would have fixed the controls and gone on
                # testing the wrong outcome.
                #
                # The fallback is ORDERED, not merged: an exact target match
                # still wins, so a project holding two registrations for one
                # feature -- which is what `0d6a76e` built the filter for --
                # keeps testing each of them without a refusal.
                preflight = self._registered_test_mismatch(
                    self._lookup_registration(feature, target=target)
                    or self._lookup_registration(feature),
                    target=target, controls=controls, stratify_by=stratify_by, frame=df,
                )
                if preflight:
                    return preflight, False, "InvalidArguments"

                # THE ADJUSTED READING, RUN RATHER THAN ASKED FOR.
                #
                # MEASURED over four BLADE runs. `mortgage` sent ten controls
                # and scored 11/12; `amtl` sent the three the QUESTION TEXT
                # named; `soccer` and `fish` sent none at all and answered a
                # causal question with one and four unadjusted associations.
                # Nothing in the harness differed between them: `test_hypothesis`
                # is in `_DATASET_REACHABLE`, so its full block — including the
                # two sentences of HOW TO THINK telling the model to hold columns
                # fixed — was on screen every turn, and `controls` had its own
                # described key in the wire schema's discriminated branch. The
                # argument was offered and described; it was not taken. That is
                # the fifth measurement of the finding the sensitivity probe
                # below records: TELLING DOES NOT WORK, so the harness runs the
                # other reading itself.
                #
                # NOTHING IS DECIDED, and the crude test is NOT replaced. The
                # headline below stays whichever test the model's own arguments
                # chose — with its assumption diagnostics, which on `fish`
                # caught a pearson/spearman gap of 0.62 that a regression would
                # not have reported. The adjusted fit is appended beside it,
                # both estimates on screen, and the run has to say which it
                # means.
                #
                # THE HARNESS DOES NOT WRITE ITS GUESS ONTO THE RUN'S ACTION.
                #
                # An earlier version set `action["controls"]` to the fitted set,
                # so `analysis_spec` would read the adjusted model back as the
                # analysis THIS RUN CHOSE. It did not choose it. The probe's
                # whole principle, two paragraphs up, is that nothing is
                # decided -- and recording the harness's control set as the
                # run's stated analysis is deciding, in the one place a reader
                # cannot see that it happened.
                #
                # MEASURED, and this is why it matters rather than being a
                # scruple. Replaying `fish`: three of the four tests would have
                # been recorded as adjusted for `fish_caught`, and
                # `fish_per_hour = fish_caught / hours` -- the target's own
                # numerator, a MEDIATOR. Conditioning on one does not remove
                # bias, it creates it. `derived_inputs` cannot catch that case
                # because the file arrived in the workspace already derived, so
                # no `derive` step exists to read -- which is not a benchmark
                # artefact but an ordinary user uploading a CSV that already
                # has a rate column in it.
                #
                # So both readings go on screen and into the ledger, where they
                # are citable and visibly the harness's, and the run adopts
                # them by SENDING controls itself -- at which point the analysis
                # it states is one it actually chose.
                adjusted_note = ""
                offered: list[str] = []
                why = ""
                if not controls and not stratify_by:
                    try:
                        offered, why = admissible_controls(
                            df, feature, target,
                            exclude=(derived_inputs(self._steps_so_far, target)
                                     | derived_inputs(self._steps_so_far, feature)),
                        )
                    except Exception:  # pragma: no cover - never break a test
                        logger.debug("the control screen failed", exc_info=True)
                        offered, why = [], "the control screen could not be run on this file"

                def _adjusted_note(second: dict[str, Any]) -> str:
                    """Both readings, or the reason there is only one.

                    `second` is fitted by the SAME engine the headline used —
                    `multivariate` on exchangeable rows, `timeseries` on ordered
                    ones. An OLS adjusted fit printed beside a temporal refusal
                    would be exactly the confident wrong number that branch
                    exists to refuse.
                    """
                    if (second.get("status") == "ok"
                            and (second.get("adjusted") or {}).get("available")):
                        self.ledger.add_test(
                            second,
                            ref_id=f"step-{step_index}:test_hypothesis:adjusted",
                            columns=[feature, target, *offered],
                        )
                        # AND WHICH FILE IT READ. All FOUR exits, for the reason
                        # `_finish`'s findings block is at the one return: a checker that
                        # can tell two tests apart on three doors and not the fourth
                        # measures the door, not the class. `_stamp_source_path` says why
                        # this is not a kwarg on `add_test` yet.
                        self._stamp_source_path(
                            f"step-{step_index}:test_hypothesis:adjusted", path)
                        return (
                            "\n\nADJUSTED READING — the harness ran this; you did not ask "
                            "for it. The test above holds nothing fixed. These columns "
                            "are measured, in this file, to associate with BOTH "
                            f"'{feature}' and '{target}', so each is a candidate "
                            f"explanation of their association: {offered}. The same "
                            "association with them held fixed:\n"
                            + self._multivariate_detail(second)
                            + "\n\nWHAT MAY BE A CONTROL HERE: a column associated with "
                            "both sides at "
                            f"{_ADJUSTED_MIN_STRENGTH} or more, that is not a near-perfect "
                            "restatement of either, that is not an identifier, and that "
                            "the model can hold fixed. Everything else was refused.\n"
                            "THE LIMIT, and the reason neither number is chosen for you: "
                            "a mediator (X -> C -> Y) and a collider (X -> C <- Y) "
                            "associate with both sides exactly as a confounder does, and "
                            "these rows cannot tell the three apart. Adjusting for a "
                            "mediator or a collider makes the answer WORSE. If any of "
                            f"{offered} is a consequence of '{feature}' rather than a "
                            "cause of it, the crude estimate is the right one — say which "
                            "reading you mean and why. This step's `controls` records the "
                            "set that was fitted."
                        )
                    return (
                        "\n\nADJUSTED READING: none — "
                        + (why if not offered else
                           "the adjusted model did not fit: "
                           + str(second.get("reason") or "no reason reported"))
                        + ". Nothing is held fixed above and nothing could be, so as "
                        "far as these rows can tell this association is bivariate."
                    )

                # ---- ordered rows: temporal, not cross-sectional ----------
                # Both branches below assume the rows are EXCHANGEABLE. Measured
                # through this tool on 200 pairs of independent random walks,
                # n=300: 176/200 = 88.0% reported significant — and 89-99% on
                # genuinely related pairs, i.e. no discrimination whatsoever.
                # `timeseries.analyse` gates on stationarity first and refuses a
                # level regression between two integrated series, which is the
                # only correct answer there; the refusal carries the first-
                # differences fit, so the user is refused and answered at once.
                #
                # `stratify_by` stays cross-sectional: a Simpson's reversal
                # inside levels is a different question and `timeseries` does
                # not estimate it. Saying so beats silently dropping it.
                order = None
                order_why = ""
                if not stratify_by:
                    from app.engines import dataset_nature as _dn

                    # ONE verdict. `dataset_nature` decided whether this file is
                    # temporal once, cached on its sha256, and that same verdict
                    # is already in the prompt this turn -- so the model was told
                    # the rows are ordered BEFORE it picked this test instead of
                    # being refused after. `order_for` answers the case the old
                    # `exclude=wanted` answered: an axis that is itself under
                    # test cannot also order the test, and it returns the
                    # sentence saying so.
                    nature = _dn.describe(wt.resolve_in_project(pid, path))
                    column, order_why = nature.order_for(exclude=wanted)
                    order = nature.order_detail if column else None
                if order:
                    from app.engines import timeseries as _ts

                    ts = _ts.analyse(
                        df, feature, target, controls=controls, order_by=order["column"]
                    )
                    if ts.get("status") == "error":
                        return (
                            "The temporal test could not be run: "
                            + str(ts.get("reason") or "no reason reported")
                            + "\n" + _obs(ts)[:2000],
                            False, "ExecutionFailed",
                        )
                    refused = ts.get("status") == "refused"
                    if not controls and not stratify_by:
                        # Fitted on the SAME axis as the headline. A control
                        # cannot also be the clock, so one that is the ordering
                        # column is dropped rather than fought over.
                        dropped = [c for c in offered if c == order["column"]]
                        offered = [c for c in offered if c != order["column"]]
                        if dropped and not offered:
                            why = (
                                f"the only admissible column was '{order['column']}', which "
                                "is the clock ordering these rows and so cannot also be "
                                "held fixed in a fit along it"
                            )
                        adjusted_note = _adjusted_note(
                            _ts.analyse(df, feature, target, controls=offered,
                                        order_by=order["column"])
                            if offered else {}
                        )
                    # `observed_from_result` recognises multivariate's
                    # crude/adjusted FitResult shape by the presence of
                    # `reversal`. `timeseries` emits the identical blocks and no
                    # reversal, so without this every temporal test adjudicated
                    # INCONCLUSIVE. Nothing is invented: a temporal fit really
                    # is not stratified, and the headline rule (use `adjusted`
                    # only when it fitted) is copied so the verdict is passed
                    # the SAME estimate that is reported.
                    view = {**ts, "reversal": {
                        "verdict": "not assessed",
                        "detail": "a temporal fit is not stratified",
                    }}
                    if not (view.get("adjusted") or {}).get("available"):
                        view["adjusted"] = None
                    # How many distinct periods the evidence covers. Until this
                    # line `ledger.time_points()` had ZERO producers, so an
                    # unhedged TRUE temporal sentence ("revenue rose across the
                    # four quarters") was UNGROUNDED and zeroed the whole
                    # answer's confidence. It is stamped as the harness's own
                    # evidence because `add_test` deliberately strips
                    # `time_points` out of a result dict — that key can license
                    # a claim class, and a result block is parsed from stdout.
                    self.ledger.add(Evidence(
                        kind=EvidenceKind.DATASET_PROFILE,
                        content=(
                            f"the rows are ordered by {order['column']} and cover "
                            f"{order['n_periods']} distinct time points"
                        ),
                        ref_id=f"step-{step_index}:order",
                        meta={"time_points": int(order["n_periods"])},
                    ))
                    # A refusal reports no level estimate, but its differenced
                    # fit is a real measurement of the same columns, so one of
                    # the two is always worth grounding — and neither is worth
                    # grounding when both are absent.
                    if not refused or ts.get("differenced_p_value") is not None:
                        self.ledger.add_test(
                            view,
                            ref_id=f"step-{step_index}:test_hypothesis",
                            columns=[feature, target, *controls],
                        )
                        # AND WHICH FILE IT READ. All FOUR exits, for the reason
                        # `_finish`'s findings block is at the one return: a checker that
                        # can tell two tests apart on three doors and not the fourth
                        # measures the door, not the class. `_stamp_source_path` says why
                        # this is not a kwarg on `add_test` yet.
                        self._stamp_source_path(
                            f"step-{step_index}:test_hypothesis", path)
                    return self._finish_test(
                        result=view, feature=feature, target=target,
                        # A differenced fit the model may act on is a test
                        # spent, so it enters the denominator when the level
                        # fit was refused. Leaving it out understates the
                        # correction owed.
                        p_value=(ts.get("differenced_p_value") if refused
                                 else ts.get("p_value")),
                        n_used=int(ts.get("n") or 0), step_index=step_index,
                        header=(
                            f"TEST: timeseries  feature={feature}  target={target}  "
                            f"n={ts.get('n')}  status={ts.get('status')}  "
                            f"order_by={ts.get('order_by')}  model={ts.get('model')}  "
                            f"measure={ts.get('effect_measure')}"
                            + (f"  controls={controls}" if controls else "")
                        ),
                        detail=self._temporal_detail(ts) + adjusted_note,
                    )

                # ---- adjusted / stratified -------------------------------
                # This is the branch the product is sold on. Until it existed
                # the whole measuring surface was bivariate, so a hypothesis
                # about an ADJUSTED odds ratio was answered with a Pearson r and
                # the harness called that a pass. `controls` holds columns fixed;
                # `stratify_by` re-estimates inside every level and compares the
                # signs, which is what makes a Simpson's-paradox reversal a
                # measured fact rather than a paragraph in a prompt.
                if controls or stratify_by:
                    from app.engines import multivariate as _mv

                    mv = _mv.analyse(
                        df, feature, target, controls=controls, stratify_by=stratify_by
                    )
                    if mv.get("status") != "ok":
                        return (
                            "The adjusted model did not fit: "
                            + str(mv.get("reason") or "no reason reported")
                            + "\n" + _obs(mv)[:2000],
                            False, "ExecutionFailed",
                        )
                    p_value = mv.get("p_value")
                    n_used = int(mv.get("n") or 0)
                    # Which columns this test actually held together. A claim
                    # about the joint behaviour of three columns is not answered
                    # by a test over two of them, and this set is what lets the
                    # gate check that — it is why a relational claim like "the
                    # sign reverses inside each tier" can ground at all.
                    self.ledger.add_test(
                        mv,
                        ref_id=f"step-{step_index}:test_hypothesis",
                        columns=[feature, target, *controls]
                        + ([stratify_by] if stratify_by else []),
                    )
                    # AND WHICH FILE IT READ. All FOUR exits, for the reason
                    # `_finish`'s findings block is at the one return: a checker that
                    # can tell two tests apart on three doors and not the fourth
                    # measures the door, not the class. `_stamp_source_path` says why
                    # this is not a kwarg on `add_test` yet.
                    self._stamp_source_path(
                        f"step-{step_index}:test_hypothesis", path)
                    return self._finish_test(
                        result=mv, feature=feature, target=target, p_value=p_value,
                        n_used=n_used, step_index=step_index,
                        header=(
                            f"TEST: multivariate  feature={feature}  target={target}  "
                            f"n={n_used}  model={mv.get('model')}  "
                            f"measure={mv.get('effect_measure')}"
                            + (f"  controls={controls}" if controls else "")
                            + (f"  stratify_by={stratify_by}" if stratify_by else "")
                            # WHY THIS ROUTE AND NOT `timeseries`. See
                            # `_why_not_ordered`: the reason was computed and
                            # dropped, so the model saw a test name with no
                            # account of the choice behind it.
                            + self._why_not_ordered(order_why)
                        ),
                        detail=self._multivariate_detail(mv),
                    )

                # ---- bivariate (unchanged) -------------------------------
                y = _pd.to_numeric(df[target], errors="coerce")
                x_num = _pd.to_numeric(df[feature], errors="coerce")
                # A column is numeric when its VALUES are numbers, not when
                # enough of them are. At 0.8 a genuine measurement with 30%
                # missing fell to the categorical branch and became an ANOVA
                # over ~200 groups — one group per distinct value — which is a
                # different question, silently answered, under the same label.
                #
                # `parsed` is the share of NON-MISSING values that parse. A
                # missing value says nothing about the column's type, so it is
                # excluded from the denominator rather than counted as evidence
                # against it. The multivariate path already draws this line
                # (`_numeric_fraction` divided by the row count and had exactly
                # this bug, fixed in an earlier cycle); this is the bivariate
                # branch inheriting the same rule instead of keeping a second.
                present = df[feature].notna()
                n_present = int(present.sum())
                parsed = float(x_num[present].notna().mean()) if n_present else 0.0
                numeric = parsed >= 0.9

                if numeric:
                    pair = _pd.concat([x_num, y], axis=1).dropna()
                    diag = pearson_diagnostics(pair.iloc[:, 0], pair.iloc[:, 1])
                else:
                    pair = _pd.concat([df[feature], y], axis=1).dropna()
                    pair.columns = ["g", "y"]
                    groups = [g["y"].tolist() for _, g in pair.groupby("g") if len(g) >= 2]
                    diag = anova_diagnostics(groups)

                # The diagnostics never emit a key called "p_value": pearson
                # returns pearson_p (plus spearman_p), anova returns
                # recommended_p / welch_p / classic_p. Reading "p_value" made
                # every entry None, so benjamini_hochberg filtered them all out
                # and reported n_tests=0 — a multiplicity correction that
                # corrected nothing, presented to the model as if it had.
                p_value = (
                    diag.get("recommended_p")
                    if not numeric
                    else diag.get("pearson_p")
                )
                if p_value is None:
                    p_value = diag.get("welch_p") or diag.get("classic_p")
                legacy = {
                    "test": "pearson" if numeric else "anova",
                    "feature": feature, "target": target,
                    "n": int(len(pair)), "p_value": p_value,
                }
                legacy["pearson_r" if numeric else "welch_f"] = (
                    diag.get("pearson_r") if numeric else diag.get("welch_f")
                )
                # THE EFFECT SIZE, which `anova_diagnostics` computes and this
                # dict used to drop. `legacy` is what reaches the adjudicator
                # and the program ledger, so a test was being filed with its p
                # and its F and no measure of HOW BIG the thing was — and a
                # six-month trajectory of p-values says nothing about whether
                # the effect ever mattered. MEASURED, alpha 10B: the report
                # printed omega-squared = -0.0006 and the stored record had no
                # effect size in it at all.
                for key in ("eta_squared", "omega_squared"):
                    if diag.get(key) is not None:
                        legacy[key] = diag[key]
                # AND WHICH COLUMNS IT HELD TOGETHER, which this branch computed
                # and then did not file.
                #
                # `test_hypothesis` has FOUR exits -- temporal, adjusted-reading,
                # adjusted/stratified, and this one -- and three of them call
                # `add_test` with `columns=`. THIS one, the plain bivariate test,
                # is both the default exit and the only one that never did. So
                # the run recorded a `statistical_test` evidence item carrying no
                # meta at all, and `_judge_relational` reads
                # `meta['measured_columns']`: it reported "no test in this run
                # measured two or more columns together" about the test that had
                # just run, denied certification on a correct sentence, and the
                # run spent gate refusals rewriting an answer that was right.
                #
                # MEASURED, field t3, the run's own persisted evidence
                # (`workspace/field-t3/evidence.labrynn`): the item is
                # `step-6:test_hypothesis`, its content opens
                # `TEST: anova  feature=arm  target=yield_kg  n=180` -- this
                # branch's header, so this branch -- and its meta is `{}`.
                # BUILD_SCINOTATION §6 records the same verdict from the live
                # run, and called it the highest-value item left on that trace.
                #
                # NOT AT THE SHARED EXIT, which was the other option and is
                # wrong. `_finish_test` is reached by all four branches, but the
                # temporal one deliberately DOES NOT ground a refused level fit
                # with no differenced estimate; a writer at the shared exit would
                # have to re-derive that refusal from `result['status']`, which
                # is a second copy of a decision already made 60 lines up -- this
                # project's dominant defect class. The branch that knows what it
                # measured is the branch that files it.
                #
                # `controls` and `stratify_by` are both empty here by
                # construction (the branch above returns when either is set).
                # The expression is still the siblings' expression so that
                # moving the guard cannot silently narrow what gets filed.
                self.ledger.add_test(
                    legacy,
                    ref_id=f"step-{step_index}:test_hypothesis",
                    columns=[feature, target, *controls]
                    + ([stratify_by] if stratify_by else []),
                )
                # AND WHICH FILE IT READ. All FOUR exits, for the reason
                # `_finish`'s findings block is at the one return: a checker that
                # can tell two tests apart on three doors and not the fourth
                # measures the door, not the class. `_stamp_source_path` says why
                # this is not a kwarg on `add_test` yet.
                self._stamp_source_path(
                    f"step-{step_index}:test_hypothesis", path)
                if not controls and not stratify_by:
                    from app.engines import multivariate as _mv_probe

                    adjusted_note = _adjusted_note(
                        _mv_probe.analyse(df, feature, target, controls=offered)
                        if offered else {}
                    )
                return self._finish_test(
                    result=legacy, feature=feature, target=target, p_value=p_value,
                    n_used=int(len(pair)), step_index=step_index,
                    header=(
                        f"TEST: {'pearson' if numeric else 'anova'}  feature={feature}  "
                        f"target={target}  n={len(pair)}"
                    ),
                    detail=_obs(diag)[:2500] + adjusted_note,
                )

            if tool == "test_precedence":
                from app.engines import data_engine as _de
                from app.engines import leadlag as _ll
                import pandas as _pd

                path = str(action.get("path") or "")
                feature = str(action.get("feature") or "")
                target = str(action.get("target") or "")
                controls = [
                    str(c).strip() for c in (action.get("controls") or []) if str(c).strip()
                ]
                order_by = str(action.get("order_by") or "").strip() or None
                try:
                    max_lag = max(1, int(action.get("max_lag") or 12))
                except (TypeError, ValueError):
                    max_lag = 12
                if not feature or not target:
                    return (
                        "test_precedence needs 'feature' and 'target': it answers whether "
                        "`feature` precedes `target` in time.",
                        False, "InvalidArguments",
                    )

                df = _pd.read_csv(wt.resolve_in_project(pid, path))
                wanted = [feature, target] + controls + ([order_by] if order_by else [])
                missing = [c for c in wanted if c not in df.columns]
                if missing:
                    return (
                        f"{missing} is not a column. Available: {list(df.columns)}",
                        False, "InvalidArguments",
                    )
                if order_by is None:
                    from app.engines import dataset_nature as _dn

                    # Read the run's one verdict rather than asking again: this
                    # branch and test_hypothesis's used to be able to disagree
                    # about the same file.
                    order_by, _order_why = _dn.describe(
                        wt.resolve_in_project(pid, path)
                    ).order_for(exclude=[feature, target, *controls])
                if order_by is None:
                    # Precedence is a statement about ORDER. Running it on rows
                    # whose order is the order they happen to sit in the file
                    # would answer a question the data cannot pose.
                    return (
                        "test_precedence needs rows that are ordered in time, and no column "
                        f"in {path} orders these rows. Pass `order_by` naming the time "
                        "column, or use test_hypothesis — 'does X precede Y' is not a "
                        "question this file can answer.",
                        False, "InvalidArguments",
                    )

                out = _ll.analyse(
                    df, feature, target, order_by=order_by,
                    controls=controls, max_lag=max_lag,
                )
                direction = str(out.get("direction") or "ASSUMPTION_VIOLATED")
                # Every verdict gets a sentence a report can carry. REFLECTS is
                # the reason this tool exists: a research engine that can only
                # report discoveries is a correlation printer with manners, and
                # "it reflects" is the answer the flagship demo's fourth
                # hypothesis actually has.
                cross = out.get("cross_correlation") or {}
                pre = out.get("precedence") or {}
                # HOW MANY PERIODS THE ROWS SPAN — the evidence `_judge_temporal`
                # reads, and until this line `test_precedence` did not record it.
                #
                # THE DEFECT THIS CLOSES: `time_points` had exactly one producer,
                # the ordered branch of `test_hypothesis`. So the tool whose ONLY
                # subject is order in time could not license a sentence about
                # order in time — a run answered "fraud rises through the
                # quarter", was refused for an unhedged temporal claim, was told
                # by the refusal to run test_precedence, ran it, and was refused
                # identically. `add_test` below cannot carry it: it deliberately
                # strips `time_points` out of a result dict, because that key
                # licenses a claim CLASS and a result dict can be parsed from
                # model stdout. So it is stamped as the harness's own evidence,
                # the same way and for the same reason as in `test_hypothesis`.
                #
                # STAMPED ONLY IF `order_by` IS A CLOCK, and counted off that
                # clock's periods rather than off `nunique()`.
                #
                # `order_by` is MODEL-SUPPLIED and the only check above it is
                # "is that a column", so the first version of this stamp read
                # any identifier as periods: on a 300-row cross-section,
                # `order_by='merchant_id'` recorded 300 time points and
                # certified "fee levels rose steadily over the period" against a
                # file that records no time at all — the auto-detect branch
                # forty lines up refuses that same file, and the caller-supplied
                # path walked around its guard.
                #
                # `order_kind` is THE canonical detector, the same one
                # `dataset_nature` runs to produce the verdict that branch
                # reads, applied here to the column the caller named — so both
                # paths answer "is there a clock" the same way, and neither is a
                # second opinion about the file. Its `n_periods` is what makes
                # the stamped number mean periods.
                #
                # The lead-lag itself still runs: ordering rows by a column the
                # caller names is a question the caller may ask. It is the
                # TEMPORAL CLAIM CLASS that a non-clock does not license.
                _clock = _de.order_kind(df[order_by])
                if _clock:
                    self.ledger.add(Evidence(
                        kind=EvidenceKind.DATASET_PROFILE,
                        content=(
                            f"the rows are ordered by {order_by} and cover "
                            f"{int(_clock['n_periods'])} distinct time points"
                        ),
                        ref_id=f"step-{step_index}:order",
                        meta={"time_points": int(_clock["n_periods"])},
                    ))
                # The HEADLINE numbers, not the whole object. `out` carries a
                # 25-entry rho profile; admitting all of it would widen the
                # grounding pool by two dozen incidental correlations, which is
                # the same defect the ledger already guards against for dataset
                # profiles. These are the figures a report would cite.
                self.ledger.add_test(
                    {
                        "test": "leadlag", "feature": feature, "target": target,
                        "controls": controls, "direction": direction,
                        "n": cross.get("n"),
                        "peak_lag": cross.get("peak_lag"),
                        "peak_rho": cross.get("peak_rho"),
                        "asymmetry_p_value": (cross.get("asymmetry") or {}).get("p_value"),
                        "forward_p_value": (pre.get("forward") or {}).get("p_value"),
                        "reverse_p_value": (pre.get("reverse") or {}).get("p_value"),
                    },
                    ref_id=f"step-{step_index}:test_precedence",
                    columns=[feature, target, *controls],
                )
                # Two nested F tests were spent here and neither is on the flat
                # contract as a headline p-value, so they are declared rather
                # than quietly left out of the false-discovery denominator.
                self.uncounted_tests.append({
                    "source": "test_precedence",
                    "step": step_index,
                    "detected_call_sites": 2,
                    "counted_in_denominator": False,
                    "detail": (
                        f"the bidirectional nested F for {feature} <-> {target}. Two tests, "
                        "reported as a direction rather than as a headline p-value, so "
                        "neither entered the BH denominator."
                    ),
                })
                body = [
                    f"PRECEDENCE: {direction}  feature={feature}  target={target}  "
                    f"order_by={order_by}  max_lag={max_lag}"
                    + (f"  controls={controls}" if controls else ""),
                    "",
                    _PRECEDENCE_MEANING.get(direction, ""),
                    "",
                    str(out.get("summary") or out.get("reason") or ""),
                ]
                if out.get("differenced_direction"):
                    body.append(
                        f"ON FIRST DIFFERENCES the direction is "
                        f"{out['differenced_direction']} — on trending series the level "
                        "test refuses almost every time, so this is usually the answer."
                    )
                if cross.get("available"):
                    body.append(
                        f"CROSS-CORRELATION: peak at lag {cross.get('peak_lag')} "
                        f"(rho={cross.get('peak_rho')}), asymmetry p="
                        f"{(cross.get('asymmetry') or {}).get('p_value')}. A profile that "
                        "peaks at lag 0 is co-movement, not precedence."
                    )
                if out.get("caveat"):
                    body.append(f"CAVEAT: {out['caveat']}")
                if not _clock:
                    # Said here because the model cannot see the ledger: the
                    # rows were ordered as asked, and NOTHING about periods was
                    # recorded, so a temporal sentence will be refused and the
                    # refusal would otherwise point back at this same tool.
                    body.append(
                        f"NO CLOCK: the rows were ordered by {order_by} as asked, but its "
                        "values are not times, so this run records no time points and a "
                        "sentence about change over time will not ground. This result is "
                        f"about the order {order_by} imposes, nothing more."
                    )
                body += [
                    "",
                    "Precedence is NOT causation. Report this as timing, and say what "
                    "experiment would earn a causal claim.",
                    _obs(out)[:4000],
                ]
                return "\n".join(body)[:MAX_OBSERVATION_CHARS], True, None

            if tool == "screen_leakage":
                from app.engines import dataset_nature as _dn

                path = str(action.get("path") or "")
                target = str(action.get("target") or "")
                resolved = wt.resolve_in_project(pid, path)
                # The file's nature already ran this screen once, against the
                # profiler's own target candidate. Re-running it is a second
                # read of the same bytes and a second chance for the two answers
                # to differ; the only case that genuinely needs a fresh screen
                # is a DIFFERENT target.
                nature = _dn.describe(resolved)
                if nature.leakage is not None and (not target or target == nature.target):
                    out = nature.leakage
                    target = target or (nature.target or "")
                else:
                    import pandas as _pd
                    from app.engines.verification_engine import screen_leakage as _screen

                    profile = self.registry.invoke("dataset_profile", file_path=str(resolved))
                    out = _screen(profile, frame=_pd.read_csv(resolved), target=target or None)
                # Leaking columns into the dependency graph. Without this tier a
                # column downstream of the target ranks top as a "driver" — it
                # predicts the target almost perfectly and is worthless as a
                # handle on it.
                if target:
                    self.graphs.observe_tool("screen_leakage", out, step=step_index,
                                             target=target)
                    self.graphs.set_target(target, basis=f"step-{step_index}:screen_leakage")
                return _obs(out)[:MAX_OBSERVATION_CHARS], True, None

            if tool == "inspect_rows":
                path = str(action.get("path") or "")
                if not path:
                    return (
                        "inspect_rows needs 'path' — the file to read rows from.",
                        False, "InvalidArguments",
                    )
                out = self.registry.invoke(
                    "inspect_rows",
                    dataset_path=str(wt.resolve_in_project(pid, path)),
                    sort_by=str(action.get("sort_by") or "") or None,
                    columns=list(action.get("columns") or []) or None,
                    # Highest first by default: a listing is nearly always
                    # "which are the worst", and defaulting the other way makes
                    # the common case an argument the model has to remember.
                    descending=bool(action.get("descending", True)),
                    limit=int(action.get("limit") or 20),
                )
                if out.get("status") != "ok":
                    # A mistyped column is a bad ARGUMENT, not the measurement
                    # "this file is empty" — the `rank_signals` bare-`[]` defect
                    # again. Reported FAILED so the model fixes the input.
                    return (
                        f"inspect_rows: {out.get('status')} — {out.get('detail') or ''}",
                        False, "InvalidArguments",
                    )
                # READING A COLUMN BACK IS A DEMONSTRATION THAT IT EXISTS.
                #
                # The `transform_data` branch above already teaches the entity
                # universe the columns it WRITES, and its comment names this
                # tool as the other half of the same measurement — columns
                # "`derive` had just produced and `inspect_rows` had just read
                # back". Only the writing half was wired up.
                #
                # MEASURED, alpha 08A: six blocking verdicts, all
                # "no column named 'otif_drop' exists in the attached dataset",
                # on a column step 26 had just read out of a real file. The
                # run built it with `run_python` rather than `transform_data`,
                # so nothing registered it and the gate refused the run for
                # citing what it had demonstrably read.
                #
                # The rule is about the FILE, not the tool that made it: a
                # column present in a file this run just read exists, however
                # it got there.
                # DOES THIS TABLE AGREE WITH ITSELF? A reproduction's
                # deliverable is a comparison table, and its verdict column
                # is a claim the same script wrote about its own two
                # figures -- which nothing checked. Measured on the Gorman
                # 2014 reproduction: a row reading `330 | 324 | EXACT
                # MATCH`, in the file a user would read, with all 22 other
                # rows correct -- which is what made it believable.
                #
                # To the OBSERVATION only, never to the rows: they are the
                # tool's real output and must arrive intact.
                _contradiction = _selfcontradiction.note(out.get("rows") or [])
                # `fileColumns`, not `columns`: the latter describes THIS
                # RESULT and is narrowed by a `columns=` request, so registering
                # it taught the universe only what the call asked for.
                seen = [str(c) for c in
                        (out.get("fileColumns") or out.get("columns") or [])]
                if seen:
                    self.ledger.add(Evidence(
                        kind=EvidenceKind.DATASET_PROFILE,
                        content=f"{path} has columns: " + ", ".join(seen),
                        ref_id=f"step-{step_index}:inspect_rows",
                        meta={"columns": seen, "readFrom": path},
                    ))
                return (
                    _obs(out)[:MAX_OBSERVATION_CHARS]
                    + _contradiction,
                    True, None,
                )

            if tool == "artifact":
                # THE RUN GRAPH, READ. `run_graph` is written on every single
                # run by `record_request` / `record_agent_step` /
                # `record_result` and, until this branch, read by nothing:
                # `describe`, `versions_of`, `attest` and `restore` were four
                # correct functions with no tool and no route. MEASURED: asked
                # to restore an earlier version of a file it was about to
                # overwrite, a run wrote its own backup copy in `run_python` at
                # step 0 and recovered from that. The registry held both
                # versions, byte-exact, including one that existed nowhere on
                # disk.
                #
                # ONE TOOL, AND THE ARGUMENTS ARE THE MODE. Four functions were
                # asked for; a `mode` enum would have been a fifth thing to get
                # right and ~150 tokens of prompt on every call of every run.
                # `describe` already returns every version AND the current
                # attestation, so listing subsumes three of them, and the
                # fourth is "you also named a version".
                from app.engines import run_graph as _rg

                path = str(action.get("path") or "").strip()
                if not path:
                    return (
                        "artifact needs 'path' — the workspace-relative file whose "
                        "history you want. Call it with `path` alone first: the "
                        "version ids a restore takes are printed by that listing.",
                        False, "InvalidArguments",
                    )
                # CONSTRAINED HERE, BECAUSE THE ENGINE DOES NOT.
                # `run_graph._resolve` takes an absolute path as given and
                # joins a relative one without checking containment -- fine
                # for an in-process caller, and a content-hash oracle for
                # anything on the disk the moment a caller can choose the
                # string. Every other path-taking branch in this dispatch goes
                # through `resolve_in_project`; so does this one.
                try:
                    wt.resolve_in_project(pid, path)
                except Exception as e:
                    return str(e), False, "InvalidArguments"
                record = _rg.describe(pid, path)
                versions = record.get("versions") or []
                wanted = str(action.get("version") or "").strip()

                if not wanted:
                    # AN EMPTY HISTORY IS AN ANSWER, NOT A FAILURE, and the
                    # distinction it has to preserve is the one the registry
                    # exists for: `current.verdict` separates "nothing is on
                    # disk" from "a real file nobody ever recorded". Returning
                    # ok=False here would teach the run to stop asking.
                    note = "" if versions else (
                        "\n\nNo run has recorded this path. `current.verdict` says "
                        "whether a file is sitting there at all: `untracked` means "
                        "one is and nothing watched it being written."
                    )
                    return _obs(record)[:MAX_OBSERVATION_CHARS] + note, True, None

                # A PREFIX, BECAUSE THE LISTING PRINTS ONE. `sha256_file`
                # truncates to 16 hex characters and the node id carries the
                # first 12, so a model copying what it was shown is copying a
                # prefix. Matching on it is the difference between a working
                # tool and one that fails on its own output.
                matches = [
                    v for v in versions
                    if wanted in (v.get("nodeId"), v.get("sha256"))
                    or (v.get("sha256") and str(v["sha256"]).startswith(wanted))
                ]
                if not matches:
                    known = ", ".join(
                        f"{v.get('sha256')} ({v.get('bytes')} bytes)" for v in versions
                    ) or "none — no run has recorded this path"
                    return (
                        f"No recorded version of {path!r} matches {wanted!r}. "
                        f"Recorded: {known}.",
                        False, "InvalidArguments",
                    )
                if len(matches) > 1:
                    # REFUSED, NOT RESOLVED TO THE NEWEST. Picking one is a
                    # guess about which the caller meant, and a wrong guess
                    # here writes the wrong bytes over a file.
                    return (
                        f"{wanted!r} matches {len(matches)} recorded versions of "
                        f"{path!r}: {', '.join(str(v.get('sha256')) for v in matches)}. "
                        "Give more of the hash.",
                        False, "InvalidArguments",
                    )
                target = matches[0]

                dest_rel = str(action.get("output_path") or "").strip() or path
                try:
                    full = wt.resolve_in_project(pid, dest_rel)
                    here = wt.resolve_in_project(pid, path)
                except Exception as e:
                    return str(e), False, "InvalidArguments"
                # RESOLVED, NOT COMPARED AS STRINGS. `./derived/x.csv` and
                # `derived/x.csv` are the same file and only one of them looks
                # like `path`, so a string compare lets an in-place overwrite
                # in through the side the guard below is not watching.
                if full == here:
                    # IN PLACE IS ONLY SAFE WHILE WHAT IT REPLACES CAN ITSELF
                    # COME BACK. "Restore the earlier version" means at that
                    # path, so in-place is the default -- but the bytes there
                    # now are recoverable only if a run recorded them, and
                    # `modified` and `untracked` are exactly the two verdicts
                    # that say nobody did. An undo that is itself destructive
                    # is not an undo. It redirects rather than blocks: naming
                    # `output_path` is the way through, so nothing is lost.
                    current = record.get("current") or {}
                    if (current.get("verdict") != _rg.MISSING
                            and not current.get("recoverable")):
                        return (
                            f"REFUSED: the bytes at {path!r} right now are "
                            f"{current.get('verdict')} — no run recorded them, so "
                            "overwriting them destroys content nothing can give back. "
                            "Restore somewhere else with output_path, compare, and "
                            "move it yourself if that is what you want.",
                            False, "InvalidArguments",
                        )
                try:
                    out = _rg.restore(pid, str(target["nodeId"]), full)
                except FileNotFoundError as e:
                    # "It is gone" and "I never had it" are different apologies
                    # and `restore` already writes the right one.
                    return str(e), False, "ExecutionFailed"

                # REPORTED FOR PROMOTION, the same as `fetch_source`: this step
                # wrote a file and its name is not derivable from `path` alone.
                self._step_produced.append(dest_rel)
                # A RESTORE DOES NOT LAUNDER AUTHORSHIP. `artifact` is in
                # neither `_MODEL_AUTHORING_TOOLS` nor `_ACQUIRING_TOOLS`, so
                # `_record_authorship` would record nothing about the file it
                # just wrote — and restoring a script's own output under a
                # fresh name would hand the run model-authored bytes that
                # `_authored_by_the_model` no longer recognises. The registry
                # knows which tool wrote the version, so the authorship travels
                # with the bytes.
                if str(target.get("createdByTool") or "") in _MODEL_AUTHORING_TOOLS:
                    self._model_written.add(str(out.resolve()))
                return (
                    f"RESTORED {target.get('sha256')} ({target.get('bytes')} bytes) "
                    f"to {dest_rel!r}"
                    + (f", written by {target['createdByTool']} in step "
                       f"{target.get('createdByStep')}"
                       if target.get("createdByTool") else
                       " — a file this project was handed, with no recorded creator")
                    + ".\n" + _obs({k: target[k] for k in
                                    ("nodeId", "sha256", "bytes", "type", "typeBasis",
                                     "derivedFrom", "runId")
                                    if k in target})[:MAX_OBSERVATION_CHARS],
                    True, None,
                )

            if tool == "query_graph":
                # No required arguments: with neither a target nor a column
                # this reports what the investigation left open, which is a
                # real answer and the one a model with no specific question
                # needs.
                column = str(action.get("column") or "").strip()
                target = str(action.get("target") or "").strip()
                why = str(action.get("why") or "").strip()
                dep, know = self.graphs.dependency, self.graphs.knowledge
                body: list[str] = []
                if why:
                    # "Why does it say that?" is a PATH — from what the user
                    # asked, through the questions and tests it turned into, to
                    # the sentence in question. The chain existed and nothing
                    # could walk it.
                    hits = know.find(why)
                    if not hits:
                        body.append(
                            f"Nothing in this investigation's record matches {why!r}. "
                            "That is not the finding that it is unsupported — it means "
                            "no node carries that wording. Quote it more exactly."
                        )
                    else:
                        node = hits[0]
                        chains = know.why(node.id)
                        body.append(f"HOW {node.label!r} WAS ARRIVED AT:")
                        if not chains:
                            body.append(
                                "  Nothing connects it to anything the user asked. It is "
                                "in the record with no chain behind it, which is itself "
                                "worth reporting."
                            )
                        for chain in chains[:3]:
                            readable = [
                                (know.graph.node(n).label if know.graph.node(n) else n)
                                for n in chain
                            ]
                            body.append("  " + "\n    -> ".join(readable))
                elif column:
                    out = dep.what_if(column)
                    body.append(_obs(out)[:4000])
                elif target:
                    rows = dep.drivers_of(target)
                    if not rows:
                        body.append(
                            f"Nothing measured bears on {target!r} yet. This is not the "
                            "finding that it has no drivers — nothing has looked. Run "
                            "map_relationships on the file first."
                        )
                    else:
                        usable = [r for r in rows if r.get("usable")]
                        if not usable:
                            # Every row is leaked, quarantined or checked-and-
                            # not-real. That is a FINDING, and printing it as a
                            # ranked list invites acting on whichever
                            # disqualified column happens to sit at the top.
                            body.append(
                                f"NO USABLE HANDLE ON {target!r} HAS BEEN FOUND. Every "
                                f"column measured against it so far is disqualified — "
                                "leaked, quarantined, or checked and found not real. "
                                "This is a finding, not a ranking: do not act on the "
                                "order below."
                            )
                        else:
                            body.append(f"WHAT BEARS ON {target!r}, best-evidenced first:")
                        body.append(_obs(rows)[:4000])
                else:
                    targets = [n.label for n in dep.graph.nodes
                               if (n.attrs or {}).get("isTarget")]
                    body.append(
                        f"DEPENDENCY GRAPH: {len(dep.graph)} column(s)/source(s), "
                        f"{len(dep.graph.edges)} measured relation(s). "
                        f"Target(s) named so far: {targets or 'none'}."
                    )
                    open_qs = [n.label for n in know.unanswered()]
                    body.append(
                        "OPEN QUESTIONS raised and never answered: "
                        + (json.dumps(open_qs) if open_qs else "none recorded")
                    )
                    thin = know.standing_on_one_source()
                    if thin:
                        body.append(
                            "RESTING ON ONE EXTERNAL SOURCE: "
                            + json.dumps(thin, default=str)[:1500]
                        )
                body.append(
                    "\nThese are what this project has already MEASURED, and they are "
                    "CONTEXT rather than evidence: a figure here may come from an earlier "
                    "run whose measurements are not in this run's ledger. Re-measure "
                    "anything you intend to report. No edge here asserts causation."
                )
                return "\n".join(body)[:MAX_OBSERVATION_CHARS], True, None

            if tool == "map_relationships":
                path = str(action.get("path") or "")
                if not path:
                    return (
                        "map_relationships needs 'path' — the dataset to map. It takes no "
                        "target: it measures every usable pair, which is the point of it.",
                        False, "InvalidArguments",
                    )
                if self.state.objective and not _objective_asks_for_relationship_map(
                    self.state.objective
                ):
                    return (
                        "NOT MAPPED: map_relationships is an exploratory whole-file scan. "
                        "This objective does not ask for relationships, drivers, correlations, "
                        "confounders, or a dependency map, so running it would spend compute on "
                        "unrequested evidence. Use targeted tools such as read_file, "
                        "profile_dataset, transform_data, test_hypothesis, or train_model for "
                        "the stated task; use map_relationships only when the user asks what "
                        "relates to what.",
                        False, "NotApplicableHere",
                    )
                out = self.registry.invoke(
                    "map_relationships",
                    dataset_path=str(wt.resolve_in_project(pid, path)),
                )
                if out.get("status") != "ok":
                    # An unreadable file, or fewer than two columns that vary,
                    # is a bad ARGUMENT — not the measurement "these columns are
                    # independent". Reported as FAILED so the model fixes the
                    # input rather than concluding there is nothing here, which
                    # is the `rank_signals` bare-`[]` defect in a new costume.
                    return (
                        f"NOT MAPPED: {out.get('reason') or 'no reason reported'}",
                        False, "InvalidArguments",
                    )
                self.graphs.observe_tool(
                    "map_relationships", out, step=step_index,
                    dataset=self.dataset_path or "")
                # The summary leads. An empty `map` is a RESULT (the columns
                # look independent of one another) and the sentence saying so
                # has to arrive before a JSON body whose `map: []` reads, to a
                # model scanning it, exactly like a tool that did not run. The
                # body still follows in full because the per-pair n, the
                # `survives` three-state and `budget.skipped_conditioning` are
                # what stop an edge being over-read, and because this is the
                # observation the answer gate will cite figures back out of.
                body = out["summary"] + "\n\n" + _obs(out)
                return body[:MAX_OBSERVATION_CHARS], True, None

            if tool == "fetch_source":
                from app.engines import acquire

                url = str(action.get("url") or "").strip()
                if not url:
                    return "fetch_source needs 'url'.", False, "InvalidArguments"
                out = acquire.fetch_source(url, pid)
                if out.get("ok") and out.get("path"):
                    # REPORTED FOR PROMOTION, same reason as `read_document`:
                    # the name comes from the URL, so nothing downstream can
                    # derive it from this step's arguments. See `Step.produced`.
                    self._step_produced.append(
                        wt.relative_in_project(pid, out["path"]))
                if not out.get("ok"):
                    # ok=False means NOTHING was attached. Saying so plainly is
                    # the difference between the agent retrying and the agent
                    # analysing a file that is not there.
                    return (
                        f"NOTHING WAS ATTACHED. {out.get('error') or 'no reason reported'}",
                        False, "ExecutionFailed",
                    )
                return (
                    "ATTACHED: " + _obs(out)[:MAX_OBSERVATION_CHARS]
                    + "\nProfile it with profile_dataset before citing anything from it.",
                    True, None,
                )

            if tool == "open_page":
                from app.engines import acquire

                url = str(action.get("url") or "").strip()
                if not url:
                    return "open_page needs 'url'.", False, "InvalidArguments"
                out = acquire.open_page(url, pid)
                # REPORTED FOR PROMOTION, the same as `fetch_source`. A table
                # that exists only as HTML is written INTO the project here, and
                # nothing downstream can derive its name from this step's
                # arguments -- the URL is not the filename. Without this the
                # `_ACQUIRING_TOOLS` entry above is inert and the mtime backstop
                # still claims the file.
                for _cand in (out.get("candidates") or []):
                    if _cand.get("path"):
                        self._step_produced.append(
                            wt.relative_in_project(pid, _cand["path"]))
                # `note` is load-bearing: gated, robots and error are three
                # different facts and only one of them means "there is no data
                # here". Concluding "the page is empty" from an empty candidate
                # list without reading it is how a 403 becomes a finding.
                observation = (
                    f"NOTE (read this before concluding anything): {out.get('note')}\n"
                    + _obs(out.get("candidates") or [])
                )
                return observation[:MAX_OBSERVATION_CHARS], True, None

            if tool == "fetch_api":
                url = str(action.get("url") or "").strip()
                if not url:
                    return (
                        "fetch_api needs 'url' — the exact address the user gave you. Do not "
                        "reconstruct one from memory; ask for it.",
                        False, "InvalidArguments",
                    )
                # A credential REFERENCE is refused here rather than resolved.
                # `${NAME}` becomes a value in exactly one place —
                # `PipelineEngine.run`, immediately before the invoke — and the
                # agent is not that place: `credentials.py` rule 4 is that a
                # value is never handed to a model, and a loop that resolved one
                # would put the key in the observation, the transcript and the
                # next prompt. So the refusal SAYS where authentication belongs.
                if "${" in url:
                    # The reference must move OUT of the url, not just out of
                    # this tool. `PipelineEngine.run` resolves a step's whole
                    # args dict, and the resolved url is then returned by the
                    # capability, written to the provenance sidecar and stored
                    # in the run record — so this sentence used to point the
                    # user at the one shape that leaks the key, using FRED as
                    # the example, which authenticates by query string.
                    # `headers` and `params` are the two slots nothing echoes,
                    # and `PipelineStep.validate` refuses a reference anywhere
                    # else.
                    return (
                        "That URL holds a ${NAME} credential reference, and this tool cannot "
                        "resolve one: a key must never pass through the transcript. Build a "
                        "pipeline SOURCE node instead — design_pipeline(action=add_node, "
                        "kind=source, capability=external_api_fetch, credentials=[\"NAME\"]) "
                        "— and keep the reference OUT of the url, which is recorded: put it "
                        "in args={\"params\": {\"api_key\": \"${NAME}\"}} for query-string "
                        "auth, or args={\"headers\": {\"Authorization\": \"Bearer "
                        "${NAME}\"}} for a bearer token. Those two are the only arguments "
                        "the run resolves at the moment of the call and never records. "
                        "Public endpoints work here as they are.",
                        False, "InvalidArguments",
                    )
                out = self.registry.invoke("external_api_fetch", url=url, project_id=pid)
                return (
                    "STORED (not parsed): "
                    + _obs(out)[:MAX_OBSERVATION_CHARS]
                    + "\nProfile it with profile_dataset before citing any figure from it.",
                    True, None,
                )

            if tool == "delegate":
                jobs, refusal = self._delegations(action)
                if refusal is not None:
                    # Nothing ran, so the step must not say a tool succeeded.
                    # This used to return ok=True carrying the refusal as its
                    # observation, and `_mark_plan_step` then ticked a planned
                    # step off on the strength of a delegation that never began.
                    return refusal
                jobs, unfunded = self._affordable_delegations(jobs)

                # The subagents get the PARENT'S llm and budget — their cost
                # lands in this run's scope, because a subagent's tokens are the
                # run's tokens and a separate bucket would hide a 3-10x multiple
                # from the only accounting that can stop it.
                #
                # `context` is built HERE, from facts, and carries no history:
                # there is no parameter on `subagent.run` that could take the
                # transcript, which is what makes the isolation structural
                # rather than a rule someone has to keep. Built ONCE — every
                # subagent in this step sees the same workspace, and reading the
                # tree four times would only record four different moments of a
                # directory they are all writing into.
                sub_context = "\n".join(p for p in (
                    f"DATASET: {self.dataset_path}" if self.dataset_path else "",
                    "WORKSPACE:\n" + wt.workspace_tree(pid),
                ) if p)

                def _delegate_one(job: tuple[str, str]) -> tuple[Any, ...]:
                    """One subagent, in whatever thread it was given.

                    `_detached_evidence` is entered INSIDE the worker, not
                    around the pool: it is thread-local precisely so that N of
                    these can be open at once without the last one to finish
                    restoring the first one's detached state over the parent's
                    real evidence.
                    """
                    name, sub_objective = job
                    with self._detached_evidence() as detached:
                        try:
                            result: Any = _subagent.run(
                                name, sub_objective,
                                project_id=pid,
                                execute=self._execute,
                                llm=self.llm,
                                budget=self.budget,
                                registry=self.registry,
                                # The REAL step index. A hardcoded 0 stamped
                                # every subagent measurement `step-0:...` and
                                # froze `first_test_step` at 0 for that feature.
                                step_index=step_index,
                                context=sub_context,
                            )
                            error: Optional[BaseException] = None
                        except Exception as exc:  # noqa: BLE001
                            # Caught, not propagated, because a sibling's crash
                            # must not throw away work that succeeded — and the
                            # budget the crashed one spent still has to be
                            # declared below. A lone delegation that raises is
                            # re-raised after the loop, so the single-job path
                            # behaves exactly as it did.
                            result, error = None, exc
                    # THE ONE THING THAT CROSSES. Everything the subagent
                    # measured stays detached; who wrote which file does not,
                    # because that is the parent's protection and not the
                    # subagent's evidence. Outside the `with`, so it writes the
                    # PARENT's record. See `_adopt_provenance`.
                    self._adopt_provenance(detached)
                    return name, result, detached, error

                if len(jobs) == 1:
                    # No pool for one job: a thread here would buy nothing and
                    # cost the parent its own stack in every traceback.
                    done = [_delegate_one(jobs[0])]
                else:
                    with futures.ThreadPoolExecutor(
                        max_workers=min(len(jobs), self.MAX_PARALLEL_DELEGATIONS),
                        thread_name_prefix="delegate",
                    ) as pool:
                        done = list(pool.map(_delegate_one, jobs))

                # SPENT IS SPENT. Declared for every job including the ones that
                # raised: their tests were run and paid for, and an FDR figure
                # that quietly ignores them is understated, which is the one
                # direction it must never be wrong in.
                for name, _result, detached, _error in done:
                    self._declare_subagent_tests(name, step_index, detached)

                errors = [e for *_rest, e in done if e is not None]
                if len(errors) == len(done):
                    # Nothing came back. A broken tool reports as broken rather
                    # than as an empty result the model would read as an answer.
                    raise errors[0]

                parts: list[str] = []
                for i, (name, result, _d, error) in enumerate(done):
                    # ok=False from a subagent is a real answer, not a broken
                    # tool: an adversary that could not report says REFUTED, and
                    # that verdict counts. The two ways a delegation runs
                    # NOTHING are refused above, as arguments.
                    body = (result.observation() if error is None else
                            f"FAILED before reporting: {type(error).__name__}: {error}")
                    parts.append(body if len(done) == 1
                                 else f"--- [{i + 1}] {name} ---\n{body}")
                if unfunded:
                    # NO SILENT CAPS. A step that quietly ran two of the three
                    # things it was asked for reads, from the model's side, as
                    # three things done.
                    parts.append(
                        "NOT DELEGATED — this run's call budget could not fund "
                        + ", ".join(n for n, _o in unfunded)
                        + ". Nothing of theirs was run or measured. Delegate them "
                        "again only if the rest of the run leaves room; otherwise "
                        "do that work here.")
                return "\n\n".join(parts), True, None

            if tool == "reproduce":
                # REPRODUCTION IS A PROTOCOL, not a comparison the analysis
                # writes about itself. See `reproduce.py`: measured across five
                # papers, the run computed whatever the data would yield until
                # something resembled the paper, never ran the paper's actual
                # method, and wrote the literal string "EXACT MATCH" on eight
                # rows without comparing anything.
                #
                # Registering and reporting are ONE tool because they are one
                # protocol, and splitting them would let a run submit results
                # against claims it never registered.
                claims_in = action.get("claims") or []
                results_in = action.get("results") or []
                if not claims_in and not results_in and not str(
                    action.get("values_path") or "").strip():
                    # IS THERE A PAPER HERE AT ALL? Asked BEFORE the arguments,
                    # because the two failures need opposite things and only one
                    # of them is about arguments.
                    #
                    # `reachable_tools` already leaves `reproduce` out of a turn
                    # with no document -- correctly -- but the compressed schema
                    # deliberately keeps EVERY tool callable, so the model can
                    # "call one anyway and the harness replies with exactly the
                    # arguments it wants". That discovery route is right; what
                    # was wrong is the reply. A run with no paper was told which
                    # ARGUMENTS were missing, so it kept trying to supply them.
                    #
                    # MEASURED, BLADE `teachingratings`: EIGHT of twelve steps
                    # were `reproduce` on a CSV task with no document anywhere in
                    # the workspace. Nothing it could have sent would have
                    # worked, and nothing said so.
                    reachable = self._reachable_this_turn
                    if reachable is not None and "reproduce" not in reachable:
                        return (
                            "reproduce has nothing to work on here. It reproduces a "
                            "PAPER -- it becomes available once a document is in the "
                            "workspace, and this run has none, so no arguments would "
                            "make this call succeed.\n\n"
                            "If there is a paper to reproduce, acquire it first "
                            "(`fetch_source` or `read_document`). If the objective is "
                            "a question about the attached data, the tools that answer "
                            f"it are: {', '.join(sorted(reachable))}.",
                            False, "NotApplicableHere",
                        )
                    return (
                        "reproduce needs 'claims' (the figures the paper states, with "
                        "the paper's own method for each and a tolerance, registered "
                        "BEFORE you compute) or 'results' (what running that method "
                        "produced). The harness decides every verdict from the two; "
                        "there is no argument for writing one yourself.",
                        False, "InvalidArguments",
                    )
                protocol = _reproduce.load(pid)
                # VALUES BY REFERENCE. Read here and merged with whatever came
                # in inline, so the two shapes behave identically for the model
                # and only this one survives promotion into a pipeline.
                from_file: dict[str, Any] = {}
                if str(action.get("values_path") or "").strip():
                    try:
                        from_file = _reproduce.values_from(
                            str(wt.resolve_in_project(pid, action["values_path"])))
                    except wt.WorkspacePathError as _e:
                        return (f"values_path: {_e}", False, "InvalidArguments")
                    if not from_file:
                        return (
                            f"nothing readable in {action['values_path']!r}. It needs "
                            "an id column and a value column, or a JSON object of "
                            "{claim_id: value}.",
                            False, "InvalidArguments",
                        )
                registered: list[str] = []
                for raw in claims_in:
                    if not isinstance(raw, dict):
                        continue
                    try:
                        claim = _reproduce.Claim(
                            id=str(raw.get("id") or "").strip(),
                            quantity=str(raw.get("quantity") or "").strip(),
                            claimed=float(raw.get("claimed")),
                            method=tuple(str(x) for x in (raw.get("method") or [])),
                            tolerance=abs(float(raw.get("tolerance") or 0.0)),
                            unit=str(raw.get("unit") or "").strip(),
                            source=str(raw.get("source") or "").strip(),
                            beats=str(raw.get("beats") or "").strip(),
                            parts=tuple(str(x) for x in (raw.get("parts") or [])),
                            # PRE-REGISTRATION IS ONLY A PROPERTY IF THE ORDER
                            # IS RECORDED. The harness stamps the step; a model
                            # cannot backdate a claim to before the result.
                            registered_at_step=step_index,
                        )
                    except (TypeError, ValueError):
                        return (
                            f"a claim needs a numeric 'claimed': got "
                            f"{raw.get('claimed')!r} for {raw.get('id')!r}.",
                            False, "InvalidArguments",
                        )
                    if not claim.id or not claim.quantity:
                        return (
                            "every claim needs an 'id' and a 'quantity' — the id is "
                            "how a result is matched back to it, and the quantity is "
                            "how a reader finds it in the paper.",
                            False, "InvalidArguments",
                        )
                    # PRE-REGISTRATION IS ONLY WORTH ANYTHING IF IT IS FIXED.
                    # Re-registering a claim that already has a result would let
                    # a tolerance be widened until the gap fits inside it, which
                    # is the precise failure `Claim.tolerance` exists to prevent
                    # -- and it would be invisible, because the protocol would
                    # then read as though the wider tolerance had been there all
                    # along.
                    if claim.id in protocol.attempts:
                        prior = protocol.by_id(claim.id)
                        return (
                            f"{claim.id!r} already has a result, so it cannot be "
                            "registered again. Its claimed value and tolerance were "
                            f"fixed at step {getattr(prior, 'registered_at_step', '?')}"
                            + (f" (claimed {prior.claimed:g}, tolerance "
                               f"{prior.tolerance:g})" if prior else "")
                            + " and changing either now would mean the run chose the "
                            "target after seeing the answer. If the paper states a "
                            "DIFFERENT figure you had not registered, give it its own "
                            "id — two claims, both adjudicated.",
                            False, "InvalidArguments",
                        )
                    protocol.claims = [c for c in protocol.claims if c.id != claim.id]
                    protocol.claims.append(claim)
                    registered.append(claim.id)

                computed: dict[str, Any] = {}
                special: dict[str, Any] = {}
                variants: list[Any] = []
                trivials: list[tuple[str, Optional[float], str]] = []
                for raw in results_in:
                    if not isinstance(raw, dict):
                        continue
                    cid = str(raw.get("id") or "").strip()
                    if protocol.by_id(cid) is None:
                        return (
                            f"no claim {cid!r} was registered, so there is nothing to "
                            "compare that result against. Register the paper's figure "
                            "and its method first — a result with no pre-registered "
                            "claim is a number, not a reproduction.",
                            False, "InvalidArguments",
                        )
                    value = raw.get("value")
                    value = float(value) if isinstance(value, (int, float)) else None
                    if isinstance(raw.get("trivial"), (int, float)):
                        trivials.append((
                            cid, float(raw["trivial"]),
                            str(raw.get("variant") or "").strip() or "a cheap baseline",
                        ))
                        continue
                    if str(raw.get("variant") or "").strip():
                        variants.append(_reproduce.Variant(
                            cid, str(raw["variant"]).strip(), value))
                        continue
                    if str(raw.get("infeasible") or "").strip():
                        special[cid] = (
                            "infeasible", str(raw["infeasible"]).strip(),
                            # WHAT WAS ACTUALLY TRIED. Without it `diagnose`
                            # hands back the routes that remain instead of a
                            # verdict: one failure is not evidence that a paper
                            # cannot be checked here.
                            tuple(str(x) for x in (raw.get("tried") or [])),
                        )
                    elif str(raw.get("artifact") or "").strip():
                        special[cid] = ("artifact", str(raw["artifact"]).strip(), value)
                    else:
                        computed[cid] = value

                if from_file:
                    # A value for a claim nobody registered is not adjudicable,
                    # and silently ignoring it would let a run believe it had
                    # submitted a figure that went nowhere.
                    unknown = sorted(set(from_file) - {c.id for c in protocol.claims})
                    if unknown:
                        return (
                            f"{action['values_path']!r} names {unknown[:5]}, which are "
                            "not registered claims. Register the paper's figure and "
                            "its method first, or correct the ids in the file.",
                            False, "InvalidArguments",
                        )
                    computed.update(from_file)
                if computed or special:
                    protocol.adjudicate_all(computed)
                    for cid, info in special.items():
                        claim = protocol.by_id(cid)
                        if claim is None:
                            continue
                        if info[0] == "infeasible":
                            protocol.attempts[cid] = _reproduce.diagnose(
                                claim, info[1], tried=info[2])
                        else:
                            protocol.attempts[cid] = _reproduce.from_artifact(
                                claim, info[2], info[1])
                _reproduce.save(pid, protocol)

                body: list[str] = []
                if registered:
                    body.append(
                        f"REGISTERED at step {step_index}: {', '.join(registered)}. "
                        "These are now fixed — the claimed values and the tolerances "
                        "cannot be changed once a result is in, which is what makes "
                        "a match mean anything."
                    )
                    thin = [c.quantity for c in protocol.claims
                            if c.id in registered and not c.implementable]
                    if thin:
                        # SAID NOW, not at the end. A method too thin to
                        # implement is worth knowing before the run spends
                        # steps trying to implement it.
                        body.append(
                            "NO IMPLEMENTABLE METHOD STATED for: " + "; ".join(thin)
                            + ". Each will report `underspecified` however the numbers "
                            "come out — a figure reached by a route the paper never "
                            "described establishes nothing about the paper. If the "
                            "paper does describe the procedure, register it in full; "
                            "if it does not, that is the finding."
                        )
                if computed or special:
                    body.append(_reproduce.report(protocol))
                    body.append(_reproduce.checks_report(
                        _reproduce.consistency_checks(protocol)))
                if variants:
                    body.append(_reproduce.checks_report(
                        _reproduce.fragility(protocol, variants)))
                if trivials:
                    # DOES THE METHOD EARN ITS COMPLEXITY? Cheap, needs no
                    # hardware, and it asks what an exact reproduction never
                    # does: a trivial model that already reaches the paper's
                    # figure means the method is doing no work. See
                    # `reproduce.contribution`.
                    body.append(_reproduce.checks_report([
                        _reproduce.contribution(protocol.by_id(cid), value, label)
                        for cid, value, label in trivials
                        if protocol.by_id(cid) is not None
                    ]))
                return ("\n\n".join(x for x in body if x), True, None)

            if tool == "knowledge_context":
                # Deliberately NOT in _GROUNDING_TOOLS, and this comment is here
                # so nobody "fixes" the omission: a CORROBORATED scraped claim is
                # still not a measurement. Six independent sources saying a thing
                # is evidence about what is written down, not about the world, and
                # letting it ground a finding is exactly the collapse
                # `knowledge.py` was built to prevent.
                out = self.registry.invoke("knowledge_context", project_id=pid)
                return _obs(out), True, None

            if tool == "web_search":
                query = str(action.get("query") or "").strip()
                if not query:
                    return (
                        "web_search needs 'query' — the question in words. It searches for "
                        "an ANSWER, not for a file: fetch_source is what finds a dataset.",
                        False, "InvalidArguments",
                    )
                out = self.registry.invoke("web_search", query=query)
                results = out.get("results") or []
                # The note leads, and it is not decoration. A list of titles and
                # snippets reads exactly like a list of findings, and the one
                # sentence saying it is not has to arrive BEFORE them.
                body = [f"SEARCH RESULTS — NOT FINDINGS. {out.get('note')}"]
                if not results:
                    # Two different facts, and a bare empty list conflates them.
                    body.append(str(out.get("problem") or "") or
                                "The engine answered and had nothing for that query.")
                    body.append(str(out.get("remediation") or ""))
                body.append(_obs(results))
                return "\n".join(p for p in body if p)[:MAX_OBSERVATION_CHARS], True, None

            if tool == "read_page":
                url = str(action.get("url") or "").strip()
                if not url:
                    return "read_page needs 'url'.", False, "InvalidArguments"
                out = self.registry.invoke("web_read_page", url=url)
                # `how` and `confidence` travel WITH the text, not beside it: a
                # figure lifted off a PDF's text layer and one OCR guessed at
                # 0.55 are different evidence, and the distinction only survives
                # if it is in front of the model rather than in a return value.
                head = (
                    f"READ {out.get('finalUrl') or url} ({out.get('how')}"
                    + (f", confidence {out.get('confidence')}"
                       if out.get("confidence") is not None else "")
                    + f"), {out.get('charCount')} characters."
                )
                ident = " ".join(
                    f"{label}: {out.get(key)}" for label, key in
                    (("DOI", "doi"), ("arXiv", "arxivId")) if out.get(key)
                )
                notes = [
                    head,
                    f"Identifiers — {ident} (a URL rots; these do not)." if ident else "",
                    f"CITATION: {out.get('citation')}",
                    str(out.get("problem") or ""),
                    "",
                    "WHAT THIS IS: the text of a page someone else wrote. It is not a "
                    "measurement and it does not ground a number. Use it to learn a method "
                    "or find a source, then measure over the rows in this workspace.",
                    "",
                    str(out.get("text") or ""),
                ]
                return "\n".join(p for p in notes if p)[:MAX_OBSERVATION_CHARS], True, None

            if tool == "publish_signal":
                slug = str(action.get("slug") or "").strip()
                key = str(action.get("value_key") or "").strip()
                path = str(action.get("path") or "").strip()
                missing = [
                    n for n, v in (("slug", slug), ("value_key", key), ("path", path)) if not v
                ]
                if missing:
                    return (
                        f"publish_signal needs {', '.join(missing)}. It publishes a figure out "
                        "of a file this run produced as the next version of a signal the USER "
                        "declared; it cannot create the signal and it cannot guess the file.",
                        False, "InvalidArguments",
                    )
                # `path` goes through UNRESOLVED: `_signal_publish` resolves it
                # in the project itself now, which is what closed the hole on
                # the pipeline side (a bare `Path()` there read the engine
                # process's cwd). Resolving it a second time here would be the
                # same fact in two places, and the two-copies defect is how the
                # pipeline half came to be missing in the first place.
                out = self.registry.invoke(
                    "signal_publish", slug=slug, value_key=key,
                    dataset_path=path, project_id=pid,
                )
                return (
                    "PUBLISHED: " + _obs(out)[:MAX_OBSERVATION_CHARS]
                    + "\nThe version and its state are the signal's own; do not restate them "
                    "as a fresher measurement than they are.",
                    True, None,
                )

            if tool == "read_document":
                from app.engines import extract as _extract

                path = str(action.get("path") or "")
                if not path:
                    return "read_document needs 'path'.", False, "InvalidArguments"
                out = _extract.read_document(
                    str(wt.resolve_in_project(pid, path)), project_id=pid
                )
                if not out.get("ok"):
                    return (
                        f"COULD NOT READ: {out.get('error') or 'no reason reported'}",
                        False, "ExecutionFailed",
                    )
                # The summary carries per-page method and confidence. A figure
                # read by OCR at 0.55 is weaker evidence than one lifted off a
                # text layer, and that distinction only survives if it is put in
                # front of the model rather than left in the return value.
                body = [
                    "HOW THIS WAS READ (carry this into anything you conclude):",
                    str(out.get("summary") or ""),
                    "",
                    json.dumps(
                        {k: v for k, v in out.items() if k != "summary"},
                        indent=2, default=str,
                    ),
                ]
                if not out.get("datasetPath"):
                    body.append(
                        "\nNo unambiguous table was found, so no dataset was written. That is "
                        "a real answer for a document that is all prose — not a failure."
                    )
                # WHAT IT SAYS, not just how it was read. Everything above this
                # describes the document; none of it is the document. A 14-page
                # paper arrived here as 4,800 characters of method-and-confidence
                # and the agent, never having seen a claim, reproduced every
                # figure in it and left the "paper claimed" column empty in all
                # 108 rows of its own comparison. The text is on disk now and
                # this is the line that says so.
                # REPORTED FOR PROMOTION. This tool names its own outputs, so
                # nothing downstream can work them out from its arguments.
                for _p in (out.get("textPath"), out.get("datasetPath")):
                    if _p:
                        self._step_produced.append(wt.relative_in_project(pid, _p))
                if out.get("textPath"):
                    rel = wt.relative_in_project(pid, out["textPath"])
                    chars = int(out.get("textChars") or 0)
                    pages = 1 + chars // MAX_OBSERVATION_CHARS
                    note = [
                        f"\nTHE TEXT ITSELF is NOT above — it is written to {rel} "
                        f"({chars:,} characters, page markers included). Nothing here "
                        "quotes the document. To read what it SAYS — its claims, its "
                        "stated figures, its method — emit: "
                        + json.dumps({"tool": "read_file", "path": rel})
                        + ". A figure you have not read is not a figure you can compare "
                        "against."
                    ]
                    offsets = out.get("pageOffsets") or {}
                    if pages > 2 and offsets:
                        # SEEK, DO NOT WALK. Read front to back this file costs
                        # one step per 6,000 characters: measured, a 6-page
                        # paper took SEVEN sequential reads out of a fourteen-
                        # step run and the run then gave up without ever
                        # fetching the data it had correctly identified it
                        # needed. These offsets are exact positions recorded
                        # while the file was written, so `offset` lands on the
                        # page named — and a paper's results are in its tables,
                        # which is why the table pages are called out.
                        table_pages = list(out.get("tablePages") or [])
                        seeks = ", ".join(
                            f"p{pg}={off}" for pg, off in sorted(offsets.items())
                        )
                        note.append(
                            f"\nREADING IT FRONT TO BACK COSTS ~{pages} STEPS. Every page's "
                            f"character offset is below; pass one as `offset` to land there "
                            f"instead: {json.dumps({'tool': 'read_file', 'path': rel, 'offset': 0})}"
                            f"\n  {seeks}"
                        )
                        if table_pages:
                            note.append(
                                "  TABLES ARE ON PAGE(S) "
                                + ", ".join(str(pg) for pg in table_pages)
                                + " — a paper's reported results are usually in its "
                                "tables, so those offsets are where its claimed figures "
                                "are most likely to be."
                            )
                    body.append("\n".join(note))
                return "\n".join(body)[:MAX_OBSERVATION_CHARS], True, None

            if not str(tool or "").strip():
                # A MISSING tool is not an unknown one, and "Unknown tool ''"
                # tells the model nothing it can act on. `tool` is required on
                # every branch of the action schema, so an empty one means the
                # schema was bypassed — a text-extraction fallback after the
                # structured attempts failed — and the action never named a
                # move at all. Observed once in a run that then lost the step.
                return (
                    "No tool was named in that action. Every action needs `tool` plus that "
                    "tool's own arguments. Callable this turn: "
                    + ", ".join(sorted(reachable_tools(
                        ACTION_SCHEMA["properties"]["tool"]["enum"],
                        dataset_path=self.dataset_path, affordance_block="",
                    ))),
                    False, "InvalidArguments",
                )
            return (
                f"Unknown tool {tool!r}. Callable this turn: "
                + ", ".join(sorted(reachable_tools(
                    ACTION_SCHEMA["properties"]["tool"]["enum"],
                    dataset_path=self.dataset_path, affordance_block="",
                ))),
                False, "InvalidArguments",
            )

        except CapabilityError as e:
            return f"{type(e).__name__}: {e.message}\nremediation: {e.remediation}", False, e.error_class.value
        except Exception as e:
            return f"{type(e).__name__}: {e}", False, "ExecutionFailed"


# ---------------------------------------------------------------------------
# `self._<name>` -> `self.state.<name>`
# ---------------------------------------------------------------------------
# DERIVED FROM THE DATACLASS, not a second hand-written list. A list of names
# kept beside `RunState` would drift the moment either half gained a field, and
# both halves would keep working while it did -- which is the exact defect this
# whole record exists to close, and it would be funny to reproduce it here.
#
# The properties are why this is a WIRING change and not a parallel structure.
# Roughly thirty existing sites read and write `self._ground_refusals`,
# `self._steps_so_far` and the rest; every one of them now goes through
# `RunState` without being edited, so the record is load-bearing from the first
# commit rather than something a later commit was supposed to adopt.
def _delegate_to_state(name: str) -> property:
    """One `_name` property reading and writing `state.name`."""
    return property(
        lambda self: getattr(self.state, name),
        lambda self, value: setattr(self.state, name, value),
        None,
        f"Delegates to `RunState.{name}`. See app/engines/run_state.py.",
    )


#: Six of those fields are read WITHOUT the leading underscore across this file
#: (`self.ledger`, `self.registered`, ...), because they used to be public
#: properties over `_DETACHABLE`. These are plain naming aliases now, not
#: isolation machinery: a name that drifts out of this tuple raises here, at
#: import, where a name missing from an isolation allowlist raised nothing and
#: corrupted the parent's evidence instead. `walk_forward` is not here -- it is
#: read as `self._walk_forward`, which the loop below installs.
_PUBLIC_STATE = (
    "ledger", "tests_run", "first_test_step", "uncounted_tests",
    "registered", "adjudications",
)
if not set(_PUBLIC_STATE) <= set(RunState.field_names()):
    raise RuntimeError(
        "_PUBLIC_STATE names a field RunState does not have: "
        f"{sorted(set(_PUBLIC_STATE) - set(RunState.field_names()))}"
    )

for _field in RunState.field_names():
    if _field in _PUBLIC_STATE:
        setattr(AgentLoop, _field, _delegate_to_state(_field))
    _attr = f"_{_field}"
    # A field that ALREADY has a same-named attribute on the class is a name
    # collision, not a delegation -- refuse rather than shadow it silently.
    if hasattr(AgentLoop, _attr):
        raise RuntimeError(
            f"AgentLoop.{_attr} already exists; RunState.{_field} would shadow it"
        )
    setattr(AgentLoop, _attr, _delegate_to_state(_field))
del _field, _attr
