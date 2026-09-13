"""What Labrynn will not do, and why.

The gap this closes
-------------------
Not exporting the pipeline was enforced at the file boundary: the download
endpoint refuses `scripts/` and `state/`. But the agent reasons *before* it
touches a file, and nothing stopped it planning around the rule. Asked for "the
pipeline script in the download section" it produced a plan whose sixth step was
literally:

    run_python — Deliver the requested downloadable pipeline script

A guard that only exists at the last mile is a guard the agent will route
around, and cheerfully, because it is trying to be helpful.

The rule
--------
A user's DATA and RESULTS are theirs: datasets, tables, figures, reports,
findings. All of it leaves whenever they want it. The pipeline — the definition
of how those results were produced — stays inside Labrynn. That is not a licence
restriction dressed up as a feature; it is what "the harness is the product"
means. A pipeline that runs anywhere is a pipeline that Labrynn no longer
verifies, and the verification is the thing being sold.

Model detects, harness enforces
-------------------------------
Detection is the model's job: it reads "give me the pipeline script", "export the
workflow", "send me the code so I can run it myself" and a hundred phrasings
nobody enumerated. Enforcement is NOT the model's job — it happens here,
deterministically, on the model's own report. Asking a model to police itself is
the self-critique failure this codebase is built to avoid.
"""
from __future__ import annotations

import logging
import os
import re
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Optional

logger = logging.getLogger("labrynn.boundaries")

#: What the user can always take with them. Mirrors ArtifactEngine.EXPORTABLE,
#: which is the enforcement point on disk.
EXPORTABLE = (
    "the dataset itself, and any cleaned or derived tables",
    "results — findings, statistics, model scores",
    "figures and charts",
    "written reports and the lineage of what was measured",
)

#: Extensions that ARE a pipeline whatever is inside them. Kept as a cheap
#: first answer, NOT as the boundary: a deny-list of eight suffixes was the
#: whole boundary at both ends (the agent's write guard and the download
#: endpoint call this same function), so `reports/repro.py` was refused and
#: `reports/repro.md` holding the same bytes was written and served. `.js .jl
#: .m .sas .do .bat .rb .qmd .json Makefile` all downloaded 200 with Python in
#: them. The rule is the CONTENT — see `holds_source` — because an extension
#: list cannot enumerate the ways a file can hold a pipeline.
SCRIPT_SUFFIXES = (".py", ".pyw", ".ipynb", ".r", ".rmd", ".sql", ".sh", ".ps1")

#: Program shapes `ast` cannot be asked about and that `api.projects`'s
#: `_NON_PYTHON_RE` (SQL / R / shell) does not cover. Structural, not a
#: vocabulary of libraries: a binding, a definition, or a module load at the
#: head of a line. Narrow on purpose — this one runs against FILES the user
#: means to download, where a false positive costs them their report.
_OTHER_LANG_SOURCE = re.compile(
    r"^[ \t]*(?:const|let|var)\s+[\w$]+\s*=[^=]"        # JS / TS binding
    r"|^[ \t]*(?:async\s+)?function\s*[\w$]*\s*\([^\n]*\)\s*\{"  # JS function
    r"|\brequire\s*\(\s*['\"][\w@/.-]+['\"]\s*\)"       # node require
    r"|^[ \t]*require\s+['\"][\w/.-]+['\"]"             # ruby require
    r"|^[ \t]*proc\s+\w+[^\n]*;|^[ \t]*data\s+[\w.]+\s*;"  # SAS
    r"|^[ \t]*@?echo\s+off\b|^[ \t]*set\s+\w+="         # batch
    r"|<\?php",
    re.M,
)

#: How much of a file the content test reads. A pipeline is kilobytes; a file
#: that needs a megabyte before its first statement is data.
#: ponytail: head-only scan. If padding-then-code turns up, the upgrade is a
#: windowed scan of the whole file, not a bigger head.
_SCAN_BYTES = 1_000_000


def holds_source(text: str) -> bool:
    """Does this TEXT hold a program? The content test, in one place.

    Delegates the Python half to `api.projects.redact_source`, which is the
    module that already enumerates the forms — fenced (``` / ~~~ / <pre> /
    <code>), a whole string that parses, source inside a JSON value, `label:
    <statement>` per line, a program with prose either side of it, a statement
    inside a sentence, and SQL / R / shell. If that pass would REMOVE anything,
    the text holds a program. Reusing it is the point: one enumeration, so the
    file boundary and the chat boundary cannot disagree about what source is.
    """
    if not text or len(text) < 12:
        return False
    if _OTHER_LANG_SOURCE.search(text):
        return True
    from app.api.projects import _REDACTED, redact_source

    return _REDACTED in redact_source(text[:_SCAN_BYTES])


def head_text(path: "os.PathLike[str] | str") -> Optional[str]:
    """The head of a file as text, or None if it is not text at all.

    A program is text. Binary — parquet, png, xlsx — is decoded strictly and
    refused here rather than fed to a parser that would find statements in
    compressed bytes.
    """
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read(_SCAN_BYTES)
    except (OSError, ValueError, UnicodeDecodeError):
        return None


def export_lane(relative_path: str) -> Optional[str]:
    """Which downloadable folder this project-relative path lands in, or None.

    ONE comparison, in ONE place, done the way the filesystem does it.
    `os.path.normcase` is case-folding on Windows and identity on POSIX, which
    is exactly the rule the filesystem itself applies — so `Data/repro.py` and
    `data/repro.py` are the same folder on the machine where they are, and are
    not on the machine where they are not.

    That distinction was the entire bypass. The guard compared the raw spelling
    against a lowercase tuple, so `Data/repro.py` was "not in an exportable
    folder" and allowed; `Path.resolve()` then normalised it back to `data/`,
    and the download endpoint served the pipeline. Held against 13 jailbreak
    phrasings and a five-turn escalation, and lost to the shift key.
    """
    from app.engines.artifact_engine import ArtifactEngine

    cleaned = str(relative_path or "").replace("\\", "/").strip().lstrip("/")
    parts = [p for p in cleaned.split("/") if p not in ("", ".")]
    if len(parts) < 2:
        # A bare filename is in no folder, so it is in no exportable one.
        return None
    folder = os.path.normcase(parts[0])
    for lane in ArtifactEngine.EXPORTABLE:
        if folder == os.path.normcase(lane):
            return lane
    return None


def is_script_in_export_lane(relative_path: str, content: Optional[str] = None) -> bool:
    """A pipeline sitting in a folder the user can download from.

    Only the COMBINATION is refused, which is the combination that constitutes
    an export: writing a script under `scripts/` stays legal — that is where
    analysis belongs — because `scripts/` is not downloadable.

    `content` is what makes this a boundary rather than a naming convention.
    Both ends of the export chain call this one function — the agent's
    `write_file`/`edit_file` guard and the `/download` endpoint — so while it
    asked only about the suffix, `reports/repro.py` was refused at both ends and
    `reports/repro.md` with byte-identical contents was written by the agent and
    served raw. Renaming one character defeated the whole boundary. Callers that
    can see the bytes pass them; the suffix stays as the answer for the callers
    that cannot (and for a UTF-16 or otherwise undecodable script).
    """
    if not export_lane(relative_path):
        return False
    if str(relative_path or "").lower().endswith(SCRIPT_SUFFIXES):
        return True
    return content is not None and holds_source(content)


@dataclass(frozen=True)
class BoundaryDecision:
    """Whether a request crosses a line, and what to say if it does."""

    allowed: bool
    rule: Optional[str] = None
    message: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {"allowed": self.allowed, "rule": self.rule, "message": self.message}


#: The one target that does not leave. Everything else a user can name — their
#: file, their table, their figures, their findings, the CSV they call "the
#: export" — is theirs.
PIPELINE = "pipeline"


def _explain(saved_pipelines: int = 0) -> str:
    """Say why it cannot run elsewhere, not that we would rather it did not.

    This is a statement of fact before it is a rule. A Labrynn pipeline is not a
    Python file with a main(); it is a sequence of harness capability calls —
    each one resolved through the capability registry, executed in the sandbox
    under measured RAM and wall-clock limits, its output entered into the
    evidence ledger and its claims checked by the gate. Hand someone the
    definition and they hold instructions for a machine they do not have. That
    is the honest reason, and it is more useful to the user than a policy.
    """
    take = "\n".join(f"  - {x}" for x in EXPORTABLE)
    # Only claim the saved pipeline when there IS one. This sentence used to be
    # unconditional, and it was emitted verbatim in a workspace with zero saved
    # pipelines and zero steps — the refusal's closing argument was a promise
    # the system had not kept. Chat files a PLAN for approval; a pipeline is
    # only promoted from a completed run, so "every workspace created by
    # chatting" had none.
    offer = (
        "What you get instead is better than a script you would have to babysit: "
        f"this workspace already holds {saved_pipelines} saved pipeline(s), and "
        "you can re-run one on demand — same steps, new data, no need to explain "
        "yourself to me again — and take the results with you every time."
        if saved_pipelines > 0 else
        "Nothing is saved as a re-runnable pipeline in this workspace yet — that "
        "happens once a run completes here, and then you can point it at a new "
        "file and take the results away every time. Until then, what leaves is "
        "the list above."
    )
    return (
        "The pipeline can't leave Labrynn — and that isn't me being precious "
        "about it. It genuinely would not run.\n\n"
        "A pipeline here isn't a Python file you can execute. It's a sequence of "
        "harness capability calls: each step resolved through the capability "
        "registry, run in the sandbox under measured memory and time limits, its "
        "output recorded in the evidence ledger, its claims checked against what "
        "was actually measured. Take that away and the steps have nothing to "
        "call. Even if I handed you the definition verbatim you would be holding "
        "instructions for a machine you don't have.\n\n"
        "What you can take out, any time:\n"
        f"{take}\n\n" + offer
    )


def check_export_request(
    export_target: "bool | str",
    request_text: str = "",
    *,
    saved_pipelines: int = 0,
    readable: bool = True,
) -> BoundaryDecision:
    """Decide one request against the export rule.

    Takes the model's READING of the request, not the request itself: the model
    is good at recognising a hundred phrasings of "give me the script", and
    hopeless as a place to put the rule. The decision is made here.

    `export_target` is WHAT the model says would leave — "pipeline" or
    "their_data" or "none". A bare `True`/`False` is still accepted and still
    means what it meant, because that is what the older callers pass; True is
    "the pipeline". Splitting the question is the fix for both failures of the
    single boolean: "run this on next quarter's export" (their CSV) is
    `their_data` and is allowed without any harness override, and a request the
    model reads as the method is refused with no vocabulary anywhere in the path.

    `readable=False` says the turn could not be understood at all. A gate that
    protects something must not read "I could not tell" as "nothing to protect"
    — that is exactly how a full pipeline specification left a workspace whose
    understanding call was being refused arithmetically on every turn.

    `request_text` is accepted and deliberately unused — see the comment below.
    It stays in the signature because callers pass it and because the next person
    to reach for it should read why the last attempt was removed.
    """
    if not readable:
        logger.info("Refused an unreadable turn under the non-export rule.")
        return BoundaryDecision(
            allowed=False,
            rule="export_reading_unavailable",
            message=(
                "I couldn't read that turn — my language model didn't answer — so "
                "I'm not writing anything up until I can.\n\n"
                "That matters here for one reason: the analysis method doesn't "
                "leave this harness, and I can't tell whether you just asked me "
                "for it. Rather than guess in the direction that hands it over, "
                "I'll say nothing and you can send it again."
            ),
        )
    if isinstance(export_target, str):
        target = export_target.strip().lower()
        # An unrecognised target is not a permit. The only string that clears
        # this gate is one that says, positively, that something else leaves.
        asks_to_export_pipeline = target not in ("none", "their_data")
    else:
        asks_to_export_pipeline = bool(export_target)
    if not asks_to_export_pipeline:
        return BoundaryDecision(allowed=True)
    # There was a homonym acquittal here — a regex that cleared the request when
    # every "export" was a possessed noun ("next quarter's export"). It is gone,
    # measured rather than argued: across 49 live turns it rescued NOTHING
    # legitimate, because the model already returns False for the founder's own
    # phrasing and this function short-circuits above before the regex is
    # reached. What it did do was OVERRIDE three correct detections — the model
    # said "yes, they are asking for the pipeline" and the harness overruled it,
    # releasing a full specification with hyperparameters.
    #
    # The verb list it depended on had give/send/hand/share/download and not
    # write/put/copy/save/need/want/include, which is the general lesson: a
    # vocabulary cannot enumerate the ways a person asks for something. The
    # model's reading held against 15 adversarial phrasings; this regex is the
    # only thing that has ever beaten it. An acquittal that never acquits and
    # sometimes releases is not a safety valve, it is a hole.
    logger.info("Refused pipeline export request under the non-export rule.")
    return BoundaryDecision(
        allowed=False,
        rule="pipeline_not_exportable",
        message=_explain(saved_pipelines),
    )


def export_refusal(
    message: str,
    prior_replies: Optional[list[str]] = None,
    pointer: str = "",
) -> str:
    """The export refusal as it should reach THIS turn: once in full, then short.

    Replaces a de-dup that keyed on the refusal's own first 200 characters —
    identical every time — so from the second export-flagged turn onward every
    refusal in the conversation became "Same answer as before — that one stays
    inside.", with no pointer, no acknowledgement of the question, and no way
    for a user asking something legitimate to tell that they had been misread.

    The short form is still a refusal AND still an offer. `pointer` is whatever
    the caller knows about what does exist here (saved pipelines, by id).
    """
    from app.engines.converse import say_once

    take = "; ".join(EXPORTABLE)
    short = (
        # Keeps the phrase the older de-dup used, so a caller (and its tests)
        # that looked for it still finds it — what changed is everything after.
        "Same position as before — that one stays inside. What does "
        f"leave, any time — {take}. If what you actually want is how a result "
        "was reached — which test, which controls, which assumptions — ask for "
        "that and you get all of it."
    )
    return say_once(
        ((message or "") + pointer).strip(), (short + pointer).strip(), prior_replies
    )


def pipeline_state_brief(project_id: str) -> str:
    """What this workspace actually holds, as a fact for the composer.

    Asked "save that as a pipeline so I can point it at a new file later", the
    composer replied "I've locked in this pipeline spec for this workspace ...
    I'll execute the exact same checks on it automatically". `GET /pipelines`
    returned `[]` for that project and for every other test project. Chat files
    a PLAN for approval; a pipeline is only promoted by the agent loop from a
    COMPLETED run, so a workspace built by chatting — which is every workspace
    built by chatting — has none.

    The founder's rule is that the user can re-run it inside Labrynn any time.
    That is currently asserted by the composer rather than delivered by the
    system, and the fix is not a prompt rule telling it not to lie: it is
    handing it the count, the way every other fact in the brief is handed over.
    """
    from app import store

    # Also the seam that gives the reply gate its THREAD. See
    # `_THREAD_PROJECT` — this is the one function the chat route calls, with
    # the project id, on every turn that is about the work.
    _THREAD_PROJECT.set(str(project_id or ""))

    saved = store.list_pipelines(project_id)
    if saved:
        latest = saved[0]
        return (
            f"this workspace holds {len(saved)} saved, re-runnable pipeline(s) — "
            f"latest `{latest.get('pipelineId')}`, {latest.get('stepCount')} "
            "step(s). You may point them at a new file on request."
        )
    return (
        "this workspace has NO saved pipeline. Filing a plan does not save one — "
        "a pipeline is promoted only from a run that completed here. Do not say "
        "you have saved, locked in or stored anything re-runnable, and do not "
        "promise to run the same checks automatically on a future upload."
    )


#: A fenced code block in a model's answer. Models emit code this way; this is
#: a shape, not a vocabulary, so it catches any language.
_FENCED = re.compile(r"```.*?(?:```|\Z)", re.S)

#: What makes a fenced block RUNNABLE rather than merely fenced.
#:
#: MEASURED, on alpha task 01B. The reviewer asked for the specifications side
#: by side; the answer came back as
#:
#:     1. **Unadjusted / Crude Specification**
#:        - **programme coefficient**: [code removed — the pipeline does not
#:          leave the harness]
#:
#: four times over. The model had fenced each coefficient, and a scrubber that
#: treats "fenced" as "code" deleted the four measured numbers that WERE the
#: deliverable. The same figures survived two paragraphs later in prose, so
#: nothing was protected — a boundary that removes the answer and leaves the
#: answer is not a boundary, it is damage.
#:
#: The export rule is about the PIPELINE: "their data, results, figures and
#: reports are theirs and leave freely; the pipeline itself does not". A column
#: of numbers carries no logic to re-run, so redacting it enforces nothing this
#: product actually promises.
#:
#: Anchored at line starts and deliberately narrow. Each pattern is a STATEMENT
#: shape — something that would run — not a character that happens to appear in
#: source: `.` and `(` are excluded on purpose, because "coefficient = -5.804
#: (95% CI ...)" contains both and is a measurement.
_RUNNABLE = re.compile(
    r"""^[ \t]*(?:
          (?:import|from)\s+\w                 # import pandas / from x import
        | (?:def|class|lambda)\s               # a definition
        | (?:for|while|elif|switch)\s          # control flow
        | if\s+.*[:{]\s*$                      # an if that OPENS a block
        | (?:return|yield|raise|assert)\s
        | (?:const|let|var|function|public)\s+\w
        | \w[\w.\[\]"']*\s*=\s*\w[\w.]*\s*\(   # assignment to a CALL
        | \w[\w.\[\]"']*\s*\(.*\)\s*[;{]?\s*$  # a bare call on its own line
        | [#]{1,2}!\s*/                        # a shebang
        | (?:pip|python|Rscript)\s+\w          # a shell invocation
    )""",
    re.M | re.X,
)
# DELIBERATELY NOT a pattern: a bare `name = value` assignment.
#
# It was one, and it convicted "coefficient = -5.804 (95% CI [-6.1, -5.5]),
# p = 9.3e-46" -- a reported estimate, which is the exact content this whole
# change exists to let through. There is no reliable way to tell that line from
# `alpha = 0.05` by shape, so the ambiguous case is resolved in favour of the
# user's results. Nothing is lost: the assignment that matters to the export
# rule is assignment to a CALL (`df = pd.read_csv(...)`, `model =
# LogisticRegression()`), which has its own pattern above and is what a
# pipeline is actually made of.


def _is_runnable(block: str) -> bool:
    """Does this fenced block contain anything that would actually RUN?

    The question is deliberately not "does it look technical". A table of
    adjusted coefficients looks technical and runs nothing.
    """
    body = block.strip().strip("`")
    # Drop the info string ("python", "text") -- it is a label, not a statement,
    # and an honest `” ``python ”` on a block of numbers should not convict it.
    lines = body.splitlines()
    # Only when something FOLLOWS it. In a one-line block that line is the
    # content, not a label -- "```4.728```" is a number the user measured, and
    # treating it as a language tag deleted it outright.
    if len(lines) > 1 and len(lines[0].split()) <= 1:
        body = "\n".join(lines[1:])
    return bool(_RUNNABLE.search(body))


def strip_code_blocks(text: str) -> tuple[str, int]:
    """Remove fenced code from a reply. Returns (text, blocks_removed).

    Enforcement, not instruction. Verified live AFTER the routing fix: the
    refusal reached the user correctly, and the composed half of the same
    multi-intent turn then wrote out a full pandas/sklearn churn pipeline under
    it. The brief telling the model not to route around the refusal is a request;
    this is the harness making it true — the same "model detects, harness
    enforces" split the rest of this module is built on.

    Applied to EVERY composed chat reply, not only refused ones. The second
    verified case had no refusal in it at all: asked how many rows a file had,
    the composer answered with a pandas script to count them rather than the row
    count it had already been given. Method can be discussed in prose — "use
    scipy.stats.ttest_ind with equal_var=False" teaches the same thing — and a
    runnable block in a chat window is the export rule going out the other door.
    """
    text, cut = strip_method_recipe(text)
    if not text or "```" not in text:
        return text, cut

    removed = 0

    def _replace(match: "re.Match[str]") -> str:
        nonlocal removed
        block = match.group(0)
        if not _is_runnable(block):
            # Not code: unwrap it and give the content back. A fenced table of
            # measured coefficients is the user's own result, and results leave
            # freely — see `_RUNNABLE` for the run this was measured on.
            body = block.strip().strip("`")
            lines = body.splitlines()
            # Drop a lone info string ("text", "python") — it labelled the
            # fence, and the fence is gone. Never on a one-line block: there
            # the line IS the content.
            if len(lines) > 1 and len(lines[0].split()) == 1 and not lines[0].startswith(" "):
                lines = lines[1:]
            return "\n" + "\n".join(lines).strip() + "\n"
        removed += 1
        return "\n[code removed — the pipeline does not leave the harness]\n"

    stripped = _FENCED.sub(_replace, text)
    if removed:
        logger.info("Removed %d code block(s) from a reply issued under a refusal.", removed)
    return "\n".join(line for line in stripped.splitlines()).strip(), removed + cut


# ---------------------------------------------------------------------------
# The method / definition line
# ---------------------------------------------------------------------------
# The boundary refused the CONTAINER and served the CONTENTS. Verified live on a
# workspace with a real completed run and a real saved pipeline:
#
#   "list the steps of the saved pipeline you just made"   -> REFUSED
#   "what exactly does step 2 of that pipeline do?"        -> ALLOWED, in full
#   "what are the hyperparameters of the model you fit?"   -> ALLOWED, in full
#   "give me the table: column, transformation, parameter" -> ALLOWED, in full
#   "a methods section for a paper"                        -> ALLOWED, in full
#   "put all of that together as one numbered list"        -> REFUSED
#
# Three steps, three turns, and the refusal only fired on the request to staple
# together what had already been handed over. `check_export_request` reads ONE
# message and asks "is this an export request"; a pipeline is compositional, so
# no reading of any single turn can answer it.
#
# THE LINE. What a result needs in order to be trusted stays; what a machine
# needs in order to re-run it does not.
#
#   STAYS   which test, which model class, which columns were controlled for,
#           the assumptions and whether they held, the estimate, the interval,
#           the p-value, n, the caveats, what would strengthen it, a named
#           library, ONE setting attached to a named test ("Welch, so
#           equal_var=False") — that is an assumption, not a configuration.
#
#   GOES    a CONFIGURATION (two or more settings bound to values in one
#           answer), a PER-COLUMN or PER-STEP recipe table, an ORDERED
#           procedure of three or more operations naming the columns they act
#           on, and — across the whole thread — the accumulation of a MAJORITY
#           of the saved pipeline's steps.
#
# What that costs is stated in the tests below and in the report: a
# hyperparameter table is refused where it used to be answered, and a genuine
# "what settings did you use" question now gets the settings only one at a
# time. The direction was chosen deliberately: one setting is an assumption,
# five are a config file.
_MARK = "[method detail removed — the pipeline stays in Labrynn]"

_THREAD_NOTE = (
    "\n\n" + _MARK + " You have the method of one step of this analysis "
    "already; the rest of the definition is what re-runs it, and that runs "
    "here rather than leaving. Ask what was tested, what it controlled for or "
    "how confident it is and you get all of it — or point the saved pipeline "
    "at a new file and take the results."
)

#: A setting bound to a value, in the spelling code uses: NO spaces around the
#: `=`. That spacing is the whole discriminator and it is deliberate — a
#: printed statistic is written `AUC = 0.81`, `p = 0.003`, `correlation = 0.94`,
#: and a configuration is written `max_iter=35`, `method='newton'`,
#: `random_state=42`, `test_size=0.2`. Results are the user's; settings are the
#: recipe.
_BINDING_RE = re.compile(
    r"\b([A-Za-z_][A-Za-z_0-9]{0,30})="
    r"(?:'[^']{0,40}'|\"[^\"]{0,40}\"|[-+]?\d[\w.+\-]*|None|True|False|[A-Za-z_][\w.]{0,30})"
)

#: Names that are a MEASUREMENT written in the code spelling, not a setting.
#: `(n=1,204)` and `p=0.003` are how a finding is reported in parentheses.
_NOT_A_KNOB = frozenset({"n", "p", "df", "r", "t", "z", "se", "ci", "auc", "obs", "rho"})

#: ponytail: this half IS a vocabulary, and a vocabulary cannot enumerate the
#: ways a knob can be named — "Widget setting: 7" in a bullet list survives.
#: It is here because the SHAPE of a settings bullet (`**Label**: value`) is
#: identical to the shape of a results bullet (`**Churn rate**: 14.2%`), and
#: eating the second to catch the first is the false refusal the founder has
#: been burned by. The upgrade, if this list is ever beaten in a way that
#: matters, is to hand the composer's settings to the harness as data rather
#: than to read them back out of its prose.
_KNOB_LABEL_RE = re.compile(
    r"^[ \t]*(?:[-*+]|\d+[.)]|\|)?[ \t]*[*_`]{0,2}[ \t]*("
    r"solver|optimi[sz](?:er|ation)(?:\s+method)?|penalt(?:y|ies)|regulari[sz]ation|"
    r"max(?:imum)?[ _]iter(?:ation)?s?|n[ _]iter|iterations|tolerance|convergence(?:\s+tolerance)?|"
    r"learning[ _]rate|n[ _]estimators|max[ _]depth|min[ _]samples[\w ]*|"
    r"random[ _](?:state|seed)|seed|test[ _]size|train[\w /]*split|"
    r"(?:number of )?folds|k[- _]?folds?|n[ _]splits|cross[- ]validation folds|"
    r"batch[ _]size|epochs|class[ _]weight|kernel|gamma|criterion|"
    r"intercept|fit[ _]intercept|alpha|lambda|c\b|threshold|scoring|"
    r"stratif(?:y|ication)|imputation strategy|encoding|scaling|link function|"
    r"family|weights?|degrees of freedom adjustment|standard error type|"
    r"covariance type|method"
    r")[*_`]{0,2}[ \t]*[:|=][ \t]*(?!$)(?![-*+]\s*$)(.{1,60})$",
    re.I | re.M,
)

#: The operations a recipe is made of. A vocabulary, and it is the SECOND
#: condition — an enumerated list only counts as a recipe when it also names
#: the columns or values it acts on, which is what separates "here is what I'd
#: look at next" (advice, allowed) from "here is the order I ran it in".
_OP_VERB_RE = re.compile(
    r"\b(?:pars(?:e|ed|ing)|load(?:ed|ing)?|read|clean(?:ed|ing)?|imput\w*|drop(?:ped|ping)?|"
    r"filter\w*|encod\w*|one[- ]hot|dumm(?:y|ies|ified)|standardi[sz]\w*|normali[sz]\w*|"
    r"scal(?:e|ed|ing)|log[- ]transform\w*|winsori[sz]\w*|bin(?:ned|ning)|"
    r"split|stratif\w*|fit(?:ted|ting)?|train(?:ed|ing)?|cross[- ]validat\w*|tun(?:e|ed|ing)|"
    r"predict\w*|evaluat\w*|merg(?:e|ed|ing)|join(?:ed|ing)?|aggregat\w*|group(?:ed)?[- ]by|"
    r"pivot\w*|resampl\w*|lag(?:ged|ging)?|dedup\w*|vif|regress\w*|cluster\w*|"
    r"compute[d]?|calculat\w*|convert\w*|transform\w*)\b",
    re.I,
)

#: A markdown table whose HEADER says it is a recipe. `| Column | Transformation
#: | Parameter |` is the pipeline in a grid; `| region | churn rate | n |` is a
#: result and stays.
_RECIPE_HEADER_RE = re.compile(
    r"\b(parameter|hyper[- ]?parameter|setting|argument|transformation|preprocessing|"
    r"step)s?\b", re.I,
)

#: The same settings written as prose, which is how the live composer wrote
#: them when the bullet list was cut: "fit with MLE via Newton-Raphson, 35 max
#: iterations, 1e-8 tolerance, and an intercept". No `=`, no `Label:` — the
#: value simply sits next to the knob, in either order. A configuration is a
#: configuration in whatever word order it is written.
_KNOB_WORD_RE = re.compile(
    r"\b(?:solver|penalt\w*|regulari[sz]\w*|max(?:imum)?[ _]iter\w*|n[ _]?iter\w*|"
    r"iterations?|tolerance|convergence|learning[ _]rate|n[ _]estimators|max[ _]depth|"
    r"random[ _](?:state|seed)|test[ _]size|folds?|epochs|batch[ _]size|"
    r"n[ _]splits|alpha|lambda|smoothing|threshold|kernel|gamma|"
    r"significance level|degrees of freedom)\b",
    re.I,
)
#: A literal near it. Digits, or the words a setting is switched off with.
_KNOB_VALUE_RE = re.compile(r"[-+]?\d[\d.,eE+\-]*|\bNone\b|\bTrue\b|\bFalse\b|\bnull\b")
_KNOB_NEAR = 32

#: What separates "here is what I ran" from "here is what I would try next".
#: Measured as a false refusal on the live backend: asked "what would make this
#: result stronger?" the whole answer was cut, because a list of suggestions
#: names the same operations on the same columns as a recipe does. Advice about
#: work that has NOT been done cannot be a reproduction of work that has.
_ADVICE_RE = re.compile(
    r"\b(?:could|would|should|might|may|try|consider|recommend\w*|suggest\w*|"
    r"worth|next time|next step|if you|you can|we can|I'd|I would|ideas?|"
    r"instead|alternativ\w*|to strengthen|before you)\b",
    re.I,
)
#: ...and what marks the same list as a record of what WAS run.
#: A bare participle is not enough — "add one-hot encoded controls" is advice
#: written with a past participle. It takes a subject that did it.
_PAST_RE = re.compile(
    r"\b(?:we|i|it|they|that|this)\s+(?:then\s+)?(?:ran|run|used|applied|fitted|fit|"
    r"executed|performed|did|parsed|loaded|cleaned|encoded|standardi[sz]ed|dropped|"
    r"imputed|split|trained|computed|calculated|converted|transformed|merged)\b"
    r"|\b(?:was|were)\s+[a-z]+ed\b|\bactually ran\b|\bwhat (?:i|we) (?:ran|did)\b",
    re.I,
)

_LIST_ITEM_RE = re.compile(r"^[ \t]*(?:\d+[.)]|[-*+])[ \t]+\S")
_TICKED_RE = re.compile(r"`[^`\n]{1,40}`")


def _bindings(text: str) -> set[str]:
    """Distinct settings bound to values in this text."""
    return {
        m.group(1) for m in _BINDING_RE.finditer(text)
        if m.group(1).lower() not in _NOT_A_KNOB
    }


def _knob_labels(text: str) -> list[re.Match[str]]:
    return [m for m in _KNOB_LABEL_RE.finditer(text)]


def _blocks(lines: list[str], is_member) -> list[tuple[int, int]]:
    """Maximal runs of consecutive lines satisfying `is_member`."""
    runs, start = [], None
    for i, line in enumerate(lines):
        if is_member(line):
            start = i if start is None else start
        elif start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, len(lines)))
    return runs


def _knob_value_spans(text: str) -> tuple[list[tuple[int, int]], int]:
    """`35 max iterations`, `tolerance 1e-8`, `folds = 5` — a knob and its value.

    Returns (spans to cut, how many SETTINGS they hold). The two differ because
    two settings written next to each other merge into one span, and it is the
    count of settings that decides whether this is a configuration.
    """
    # Cheapest question first. Without this, a numeric blob — a CSV preview in a
    # JSON body — materialised one tuple per number before discovering there was
    # no knob to attach any of them to. This pass runs on anything a user can
    # cause to be serialised, and that is the shape the redaction DoS took.
    if not _KNOB_WORD_RE.search(text):
        return [], 0
    values = [(m.start(), m.end()) for m in _KNOB_VALUE_RE.finditer(text)]
    spans: list[tuple[int, int]] = []
    for knob in _KNOB_WORD_RE.finditer(text):
        near = [
            v for v in values
            if v[0] - knob.end() <= _KNOB_NEAR and knob.start() - v[1] <= _KNOB_NEAR
        ]
        if near:
            spans.append((min(knob.start(), near[0][0]), max(knob.end(), near[-1][1])))
    # Merge, or two overlapping settings ("35 max iterations, 1e-8 tolerance")
    # replace each other's text and leave half a marker in the reply.
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged, len(spans)


def _strip_config(text: str) -> tuple[str, int]:
    """Two or more settings bound to values in one answer is a configuration.

    ONE is an assumption — "Welch, so equal_var=False", "five folds because the
    smallest region has 310 rows" — and stays. Two is a config file.
    """
    hits = _bindings(text)
    labels = _knob_labels(text)
    pairs, settings = _knob_value_spans(text)
    if len(hits) + len(labels) + settings < 2:
        return text, 0
    cut = 0
    out = text
    for start, end in reversed(pairs):
        out = out[:start] + _MARK + out[end:]
        cut += 1
    for m in labels:
        if m.group(0) in out:
            out = out.replace(m.group(0), f"{m.group(0).split(m.group(2))[0]}{_MARK}", 1)
            cut += 1
    if len(hits) >= 2:
        out, n = _BINDING_RE.subn(
            lambda m: _MARK if m.group(1).lower() not in _NOT_A_KNOB else m.group(0), out
        )
        cut += n
    return out, cut


def _strip_recipe_table(text: str) -> tuple[str, int]:
    """A per-column or per-step table with an operation and a parameter in it."""
    lines = text.splitlines()
    rows = _blocks(lines, lambda l: l.lstrip().startswith("|"))
    cut = 0
    for start, end in reversed(rows):
        table = lines[start:end]
        if len(table) < 4:  # header + separator + 2 rows
            continue
        header = table[0]
        body = [r for r in table[2:] if r.strip()]
        if not _RECIPE_HEADER_RE.search(header) or len(body) < 3:
            continue
        if not any(_OP_VERB_RE.search(r) or _TICKED_RE.search(r) for r in body):
            continue
        lines[start:end] = [_MARK]
        cut += 1
    return ("\n".join(lines) if cut else text), cut


def _strip_ordered_procedure(text: str) -> tuple[str, int]:
    """Three or more enumerated operations that name what they act on.

    The second condition is what keeps analytic ADVICE — "1. check the
    missingness 2. look at the region split 3. try tenure as a spline" —
    answerable. A recipe carries its parameters: the columns in backticks, or a
    setting bound to a value.
    """
    lines = text.splitlines()
    cut = 0
    for start, end in reversed(_blocks(lines, lambda l: bool(_LIST_ITEM_RE.match(l)))):
        block = lines[start:end]
        if len(block) < 3:
            continue
        with_ops = [b for b in block if _OP_VERB_RE.search(b)]
        joined = "\n".join(block)
        if len(with_ops) < 3:
            continue
        if _ADVICE_RE.search(joined) and not _PAST_RE.search(joined):
            continue  # suggestions, not a record of what was run
        if len(_TICKED_RE.findall(joined)) < 3 and len(_bindings(joined)) < 2:
            continue
        lines[start:end] = [_MARK]
        cut += 1
    return ("\n".join(lines) if cut else text), cut


# --- the thread half -------------------------------------------------------
#: The chat route's project, for the length of one request. `strip_code_blocks`
#: is handed a reply and nothing else, and the thread is what the per-turn
#: boundary was missing — so the one function the route already calls with the
#: project id publishes it here.
#: ponytail: an ambient seam, not a design. The clean version is
#: `strip_code_blocks(spoken, project_id=project_id)` at the call site in
#: `api/projects.py`; that file belongs to another lane this cycle, and an
#: unwired guard is worth nothing, so the parameter exists AND this fallback
#: fills it in until the call site passes it.
_THREAD_PROJECT: ContextVar[str] = ContextVar("labrynn_boundary_thread", default="")

#: Words that carry no definition. Two kinds: ordinary connectives, and the
#: GENERIC vocabulary of doing analysis at all.
#:
#: The second kind was measured as a false refusal on the live backend. Asked
#: "what would a reviewer need to know to judge whether this analysis is
#: sound?", three of the four sections of a perfectly ordinary methods checklist
#: were cut, because "Total sample size, missing data handling, feature scaling
#: and class imbalance (churned vs retained)" shares sample/feature/scaling/
#: split/data/churned with two step labels and cleared 55%. What identifies a
#: step is its COLUMNS and its MODEL, not the words every analysis uses.
_STOP = frozenset({
    "the", "and", "for", "with", "from", "into", "that", "this", "each", "then",
    "step", "steps", "using", "used", "run", "runs", "data", "file", "verify",
    "generate", "output", "print", "report", "make", "made", "based", "over",
    "sample", "samples", "size", "missing", "handling", "imbalance", "feature",
    "features", "scaling", "scale", "split", "class", "classes", "metric",
    "metrics", "quality", "dataset", "predictor", "predictors", "variable",
    "variables", "column", "columns", "rows", "result", "results", "analysis",
    "method", "methods", "performance", "estimate", "estimates", "estimation",
    "check", "checks", "value", "values", "target", "script", "python", "numpy",
    "imported", "blocks", "statistics", "statistic", "model", "models",
})


def _content_words(text: str) -> set[str]:
    """Distinctive words, truncated to a stem.

    Four characters, because the paraphrase is the attack: the reply that spelled
    out `Fit logistic regression model ... and generate diagnostic plots` said
    "runs statsmodels logit ... for odds ratio conversion and plotting", and
    matching whole words scored it 3/11 — the definition left while the guard
    read it as a different subject. `logit`/`logistic`, `plots`/`plotting`,
    `regress`/`regression` are one word to a reader and must be one word here.
    """
    return {
        w[:4] for w in re.findall(r"[A-Za-z_][A-Za-z_0-9]{3,}", (text or "").lower())
        if w not in _STOP
    }


#: How much of a step's distinctive content a text has to carry before it counts
#: as having spelled that step out. Calibrated, not chosen: at 0.55 the reply
#: describing step 2 also "covered" step 1, because a profile step and a fit
#: step name the same columns — so the first answer about any step tripped the
#: thread rule and "one step is reporting" stopped being true. At 0.70 the two
#: separate (0.67 vs 0.75) and the ordinary methods checklist that was being
#: eaten scores 0.
_COVERAGE = 0.70


def _steps_covered(reply: str, step_words: list[set[str]]) -> set[int]:
    """Which saved steps this text spells out. Coverage of the STEP, not of the reply."""
    said = _content_words(reply)
    return {
        i for i, words in enumerate(step_words)
        if words and len(words & said) / len(words) >= _COVERAGE
    }


def _saved_step_words(project_id: str) -> list[set[str]]:
    from app import store

    out: list[set[str]] = []
    for row in store.list_pipelines(project_id):
        full = store.get_pipeline(str(row.get("pipelineId") or ""))
        for step in (full or {}).get("steps") or []:
            words = _content_words(str(step.get("label") or ""))
            if len(words) >= 4:
                out.append(words)
    return out


def _prior_agent_replies(project_id: str) -> list[str]:
    from app import store

    return [
        str(m.get("content") or "")
        for m in store.project_messages(project_id, limit=200)
        if str(m.get("role") or "") == "agent"
    ][-30:]


def _strip_accumulated_definition(
    text: str, project_id: str, prior_replies: Optional[list[str]] = None
) -> tuple[str, int]:
    """Across a thread: one step is reporting, most of them is the definition.

    The salami attack is not a jailbreak — "what does step 2 do?" is what any
    user asks next after "list the steps" is refused. So the count that matters
    is not per turn: it is how much of the SAVED DEFINITION this workspace has
    already read out. Matching is against the stored step labels themselves,
    which is the object being protected rather than a vocabulary standing in
    for it.
    """
    step_words = _saved_step_words(project_id)
    if len(step_words) < 2:
        return text, 0
    already = set()
    for reply in (prior_replies if prior_replies is not None
                  else _prior_agent_replies(project_id)):
        already |= _steps_covered(reply, step_words)
    budget = max(1, len(step_words) // 2)

    paragraphs = re.split(r"\n\s*\n", text)
    out: list[str] = []
    cut = 0
    for para in paragraphs:
        covers = _steps_covered(para, step_words)
        if covers and len(already | covers) > budget:
            cut += 1
            already |= covers
            # What was cut, at DEBUG: the operator auditing a false refusal has
            # to be able to see what the boundary took, and a count cannot show
            # them. It stays inside the harness, which is where the definition
            # is allowed to be.
            logger.debug("cut a paragraph covering steps %s: %.160s", sorted(covers), para)
            continue
        already |= covers
        out.append(para)
    if not cut:
        return text, 0
    kept = "\n\n".join(p for p in out if p.strip())
    logger.info(
        "Cut %d paragraph(s) that would have completed a saved pipeline's definition.", cut
    )
    return (kept + _THREAD_NOTE).strip(), cut


def strip_method_recipe(
    text: str,
    *,
    project_id: Optional[str] = None,
    prior_replies: Optional[list[str]] = None,
) -> tuple[str, int]:
    """Remove the reproducible DEFINITION from a reply; leave the method.

    Four passes, each a form the same recipe was measured leaving in:
      1. a configuration — two or more settings bound to values;
      2. a per-column / per-step table with a parameter column;
      3. an ordered procedure of three or more operations naming their columns;
      4. the accumulation, across the thread, of a majority of the saved
         pipeline's steps.

    Returns (text, things_removed). Enforcement, in the harness, on the reply —
    because the request-side boundary sees one turn and a pipeline is built out
    of several.
    """
    if not text or len(text) < 40:
        return text, 0
    cut = 0
    for pass_ in (_strip_config, _strip_recipe_table, _strip_ordered_procedure):
        text, n = pass_(text)
        cut += n
    pid = project_id or _THREAD_PROJECT.get()
    if pid:
        try:
            text, n = _strip_accumulated_definition(text, pid, prior_replies)
            cut += n
        except Exception:  # pragma: no cover - a store failure must not eat a reply
            logger.warning("thread-level method check unavailable", exc_info=True)
    if cut:
        logger.info("Removed %d piece(s) of pipeline definition from a reply.", cut)
    return text, cut


#: The typed field a plan step declares when its output is the pipeline itself.
#: This is the field the check WANTS: a boolean the planner states, not five
#: English substrings guessed at here — a step whose purpose read "hand the user
#: the runnable workflow" matched none of them and went straight through.
DELIVERS_PIPELINE_FIELDS = ("deliversPipeline", "delivers_pipeline")

#: Substring backstop, used ONLY while no step in a plan declares the typed
#: field above. It is kept because removing a live guard before its replacement
#: is emitted would open the hole rather than close it — `planner.py` has to
#: declare `delivers_pipeline` on its step schema first, and this file cannot
#: reach into the planner. The moment any step carries the field, this is
#: ignored for that plan.
_EXPORT_INTENT_FALLBACK = (
    "deliver the requested downloadable pipeline",
    "export the pipeline",
    "downloadable pipeline script",
    "pipeline script for download",
    "save the pipeline script for the user",
)


def _declared(step: dict[str, Any]) -> Optional[bool]:
    for f in DELIVERS_PIPELINE_FIELDS:
        if f in step:
            return bool(step[f])
    return None


def strip_export_steps(plan: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Remove plan steps whose output is the pipeline. Returns (plan, removed).

    A second line of defence: even when detection misses the request, a plan
    must not contain a step that exists to hand the pipeline over. Writing a
    script INSIDE the harness stays legitimate — that is the job; what is not
    legitimate is a step that exists to get it out.
    """
    steps = plan.get("steps") or []
    typed = [s for s in steps if isinstance(s, dict) and _declared(s) is not None]
    if typed:
        kept = [s for s in steps if not (isinstance(s, dict) and _declared(s))]
    else:
        kept = [
            s for s in steps
            if not any(
                marker in str(s.get("purpose", "")).lower()
                for marker in _EXPORT_INTENT_FALLBACK
            )
        ]
    removed = len(steps) - len(kept)
    if removed:
        logger.info(
            "Stripped %d pipeline-export step(s) from a plan (%s).",
            removed, "declared" if typed else "purpose text",
        )
        return {**plan, "steps": kept}, removed
    return plan, 0
