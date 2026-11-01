import ast
import asyncio
import datetime
import hashlib
import json
import logging
import re
import textwrap
import uuid
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.routing import APIRoute, request_response
from starlette.exceptions import HTTPException as StarletteHTTPException
from pydantic import BaseModel, Field

from app.engines import modes, visualization

from app import store
from app.config import settings
from app.schemas.experiment import Finding
from app.schemas.workflow import InvestigationStep, ProjectSchema

logger = logging.getLogger("labrynn.projects")


#: Field names that carry GENERATED SOURCE, at any depth of any response.
#:
#: The generated analysis code IS the pipeline: showing it hands over the thing
#: the non-export rule exists to keep inside. Redaction used to be one field
#: (`codeSnippet`) stripped on one of the several paths that serve steps, so
#: `GET /api/projects/{id}/runs` returned 39,828 characters of generated Python
#: from a real saved project — it embeds the persisted run `state` verbatim, and
#: `state` has never been through the step redactor. `GET /api/projects` was
#: safe only by accident: its Pydantic response_model happens not to declare
#: `agentAction`, so adding one field to that schema would have leaked too.
#:
#: So this is enforced by SHAPE, not by remembering to call something: every
#: response this router returns is walked and these keys are removed wherever
#: they appear, including inside `agentAction.args.code` and inside a run state
#: nobody has looked at. A new endpoint here cannot reintroduce the leak by
#: forgetting a helper, and a new nesting level cannot hide it.
_SOURCE_FIELDS = frozenset({
    "codeSnippet", "code_snippet", "codeSnippets",
    "activeCodeSnippet", "active_code_snippet",
    "code",
})

#: WHY THE KEY LIST ABOVE IS NOT THE GUARD ANY MORE.
#:
#: It was, and it served a complete runnable sklearn pipeline to the client
#: while every code-leak test passed. Three surfaces, one cause:
#:
#:   GET /{id}/messages   1,477 chars of fenced pandas/sklearn in `content`
#:   GET /{id}/plans      a runnable one-liner in `plan.steps[].detail`,
#:                        carrying the absolute host path of the user's CSV
#:   GET /{id}           traceback frames in `stdout` — generated source lines
#:                        plus the host path of the temp script
#:
#: `/plans` is the one that settles the design question: it is on THIS router,
#: so the choke point fired and the code went out anyway. The placement was
#: right and the rule was wrong. A deny-list of key names cannot protect
#: `detail`, `content`, `description`, `stdout` or `purpose` — and those are
#: exactly the free-text fields a model writes code into. Adding `/messages` to
#: a test's endpoint list would not have caught `/plans`, and the next field
#: nobody thought of would leak the same way.
#:
#: So the rule is now about the VALUE, not the key: every string in every
#: response is inspected and generated source is removed from it, at any depth,
#: under any field name, on any route this router serves.
_REDACTED = "[code removed — the pipeline does not leave the harness]"

#: Statement shapes only a program has. A printed figure does not import, loop,
#: or define anything.
_BLOCK_NODES = (
    ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef,
    ast.ClassDef, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith,
    ast.Try, ast.Lambda,
)

#: Cheap prefilter so the parser is not asked about ordinary prose.
_MAYBE_SOURCE = re.compile(r"[()=\[]|^\s*(?:import|from)\s", re.M)

#: Above this many characters only the HEAD of a string is parsed.
#:
#: The cost of this pass is attacker-controlled: `ast.parse` is superlinear on
#: pathological input, and 40 stored 80 KB messages that lex expensively and
#: then fail to parse cost 8.53s PER READ — on the event loop, so a concurrent
#: /health went from 0.89s to 9.62s. One unauthenticated GET stalled the whole
#: process. A generated pipeline is a few kilobytes; parsing the first 20 KB of
#: anything larger is strictly more coverage than the old 200 KB give-up and
#: bounds the work per string.
_PARSE_HEAD = 20_000


def is_generated_source(text: str) -> bool:
    """Does this string parse as a PROGRAM rather than as text about one?

    A shape test, not a vocabulary. `sklearn` in a string is not a leak —
    `"algorithm": "LogisticRegression"` and `"splitter": "StratifiedKFold"` are
    telemetry the UI needs, and a keyword list would strip them. What separates
    a pipeline from a sentence is that the pipeline parses.

    Deliberately conservative in one direction: a bare call with no literals in
    it (`test_hypothesis(support_tickets, churned)`) reads as a step signature
    and is KEPT, and `correlation = 0.94` — a line of stdout, not a program —
    is kept because it contains no call. Both would be false positives on the
    evidence a user is entitled to read.

    Whole-string only, deliberately: `_redact_source_span` below is what finds
    a program that has prose either side of it, so this stays the cheap,
    precise half of the pair.
    """
    text = (text or "").strip()
    if len(text) < 12 or not _MAYBE_SOURCE.search(text):
        return False
    if len(text) > _PARSE_HEAD:
        # Cut at a line boundary so a truncated statement does not turn a real
        # program into a SyntaxError and ship it.
        head = text[:_PARSE_HEAD]
        cut = head.rfind("\n")
        text = head[:cut] if cut > 12 else head
    try:
        tree = ast.parse(text)
    except Exception:  # SyntaxError, ValueError, RecursionError, MemoryError
        return False
    nodes = list(ast.walk(tree))
    if any(isinstance(n, _BLOCK_NODES) for n in nodes):
        return True
    calls = [n for n in nodes if isinstance(n, ast.Call)]
    if not calls:
        return False
    if len(tree.body) >= 2:
        return True
    # A result BOUND to a name from a call taking several arguments is a
    # pipeline step, not a step signature. `X_train, X_test = train_test_split(
    # X, y, test_size=0.2, random_state=42, stratify=y)` — the exact line the
    # composer wrote under a refusal — has no string literal, no attribute and
    # no subscript in it, so the checks below all said "prose".
    # Assignment is what separates it from `test_hypothesis(a, b)`, and the
    # two-argument floor is what keeps `chi2 = 18.4 (df=2), p` (a printed
    # statistic that happens to parse) out of it.
    if isinstance(tree.body[0], (ast.Assign, ast.AnnAssign, ast.AugAssign)) and any(
        len(c.args) + len(c.keywords) >= 2 for c in calls
    ):
        return True
    return any(
        isinstance(n, (ast.Subscript, ast.Attribute))
        or (isinstance(n, ast.Constant) and isinstance(n.value, str))
        for n in nodes
    )


#: Compiled once per workspace root. Not `lru_cache`: the root is monkeypatched
#: per test, and a cache that outlives it would redact against the wrong disk.
_PREFIX_CACHE: dict[str, tuple[re.Pattern[str], ...]] = {}


def _workspace_prefixes() -> tuple[re.Pattern[str], ...]:
    """The absolute host paths that must never appear in a client payload.

    Independent of the code leak: `data/allnull.csv` is a fact about the
    workspace, `C:\\Users\\Admin\\...\\workspace\\proj-b94\\data\\allnull.csv`
    is the operator's filesystem. The UI needs the first and has no use for the
    second.
    """
    root = str(settings.WORKSPACE_ROOT)
    cached = _PREFIX_CACHE.get(root)
    if cached is None:
        spellings = {root, root.replace("\\", "/"), root.replace("/", "\\")}
        cached = tuple(
            re.compile(re.escape(s) + r"[\\/](?:[^\\/\s'\"]+[\\/])?")
            for s in spellings if s
        )
        _PREFIX_CACHE[root] = cached
    return cached


#: The other two standard ways to fence a block. `strip_code_blocks` knows only
#: about ``` — a `~~~` fence and a `<pre>`/`<code>` element are the same
#: delivery, and both were measured surviving the whole pass.
_ALT_FENCE_RE = re.compile(
    r"~~~[^\n]*\n[\s\S]*?(?:~~~|\Z)|<pre\b[\s\S]*?(?:</pre>|\Z)|<code\b[\s\S]*?(?:</code>|\Z)",
    re.I,
)

#: Where a PROGRAM can start on a line. Not a vocabulary of libraries — a
#: vocabulary would strip `"algorithm": "LogisticRegression"`, which the UI
#: needs. These are statement openings: an import, a definition, a block
#: header, an assignment, or a call at the head of a line.
#:
#: Every repeat below is POSSESSIVE (`*+`, `++`). Where a repeated class is
#: followed by a literal that the class cannot match — `[\w.]*+\(`, `\s*+=` —
#: possessive matches exactly the same strings, because a shorter repeat would
#: leave a character the class DOES match where the literal has to be. What it
#: removes is the backtracking: `[\w.]*\(` on a 20 KB run of word characters
#: retries from every offset, which is the O(n^2) that took `redact_source` to
#: 263 s on one 80 KB string.
_CODE_START = re.compile(
    r"^[ \t]*+(?:"
    r"import\s++[A-Za-z_]|from\s++[\w.]++\s++import\s|"
    r"def\s++\w++\s*+\(|class\s++\w|async\s++def\s|"
    r"(?:for|while|with|if|elif|else|try|except|finally)\b[^\n]*:[ \t]*+$|"
    r"@[A-Za-z_][\w.]*+\s*+$|"
    r"[A-Za-z_][\w.]*+(?:\[[^\]\n]*+\])?\s*+=[^=]|"
    r"[A-Za-z_][\w.]*+\("
    r")"
)

#: A markdown list marker, so a recipe written as bullets or numbered steps is
#: read the same way as the same recipe written as lines.
_LIST_MARKER_RE = re.compile(r"^(?:[-*+]|\d+[.)])\s+")

#: Statement openings findable anywhere in a line rather than only at the start
#: of one. NARROWER than `_CODE_START` on purpose, because this pass costs a
#: parse per candidate and runs on every string in every response: an
#: assignment, an import, or a call ON AN OBJECT. A bare `Name(...)` is dropped
#: from this spelling — mid-sentence it is far more often a sentence
#: ("evaluated with StratifiedKFold(n_splits=5)") than a statement, and paying
#: eight parses for every one of those made an ordinary payload 12x slower.
#: The attribute-call spelling is anchored on the DOT, not on the name, because
#: `[A-Za-z_][\w.]*\.` has to backtrack over every dot in the run — the same
#: quadratic. `_walk_back_to_name` recovers the start of the dotted name in
#: Python, in one linear scan, so `match.start()` still points at `pd` in
#: `pd.read_csv(` and the fragment handed to the parser is unchanged.
#:
#: `(?<![\w.])` on the assignment spelling is not cosmetic. Possessive repeats
#: stop the engine RETRYING at one offset; they do not stop it TRYING every
#: offset. `finditer` over a 200 KB run of word characters would still start
#: `[A-Za-z_][\w.]*+` at each of them and consume to the end — O(n^2) with no
#: backtracking at all. Requiring the identifier to begin at a word boundary
#: leaves exactly one viable start per run.
_INLINE_START = re.compile(
    r"import\s++[A-Za-z_]|from\s++[\w.]++\s++import\s|"
    r"(?<![\w.])[A-Za-z_][\w.]*+(?:\[[^\]\n]*+\])?\s*+=[^=]|(?<=[\w.])\.[A-Za-z_]\w*+\("
)

#: Characters a dotted name is made of, for the walk-back above.
_NAME_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.")

#: The cheap question asked BEFORE the inline pass runs at all: is there a call
#: on an object, an import, or a name bound to the result of a call anywhere in
#: this string? Findings and stdout are full of `p=0.003` and `(n=1,204)`, which
#: match `_INLINE_START` and cost eight parses each to reject. Nothing here can
#: be true of a plain printed statistic.
#:
#: Linear, and a strict SUPERSET of the pattern it replaces: dropping the
#: name-before-the-dot and the name-before-the-`=` only lets MORE strings
#: through to the judge, which is `is_generated_source`. A gate can be widened
#: without touching precision; it cannot be narrowed without losing recall.
_INLINE_GATE = re.compile(
    r"(?<=[\w.])\.[A-Za-z_]\w*+\(|\bimport\s++[A-Za-z_]|"
    r"=\s*+[A-Za-z_][\w.]*+\("
)

#: Drop the last whitespace-separated word. Walking backwards a word at a time
#: is how the end of an embedded fragment is found without a tokeniser.
#:
#: On its own it could not shorten a fragment with no whitespace in it, so
#: `"no signal 'df=pd.read_csv(x);m=fit(df,y)'"` — a whole two-statement
#: program in a 404 body — shipped: one failed parse, no trim, break. It is now
#: the SECOND thing tried, after the parser's own column (`_trim_to_parse_stop`)
#: and before a single character (`_trim_one_char`).
_TRIM_TAIL = re.compile(r"\s+\S+\s*$")

#: Languages `ast` cannot be asked about. A shape test needs a parser and there
#: is none for these in the stdlib, so this half IS a vocabulary — kept narrow
#: and case-sensitive so English prose ("we select rows from the file where…")
#: does not match.
#: ponytail: keyword-shaped, unlike the Python half. If a real SQL/R/shell
#: false positive turns up, the upgrade is `sqlglot`/a tokeniser, not more words.
_NON_PYTHON_RE = re.compile(
    # The trailing clause is OPTIONAL: requiring one meant a bare projection,
    # `SELECT region, AVG(churn) FROM customers`, was served verbatim. Both
    # keywords are matched case-SENSITIVELY, which is what keeps "we select the
    # rows from the file" out of it.
    r"\bSELECT\b[\s\S]{0,4000}?\bFROM\b[ \t]*+[\w.\"'`][^\n]*"
    r"|^[ \t]*library\s*\(\s*[\w.]+\s*\)"
    r"|^[ \t]*[\w.]+\s*<-\s*\S[^\n]*"
    r"|%>%[^\n]*"
    # `uv`, `poetry`, `node`, `npm`, `npx`, `docker`, `py` and `Rscript`'s
    # friends postdate the first spelling of this list.
    r"|^[ \t]*(?:python3?|py|pip3?|uv|uvx|poetry|pipenv|hatch|node|npm|npx|pnpm|yarn|deno|bun"
    r"|docker|docker-compose|Rscript|julia|jupyter|jupyter-lab|papermill|conda|mamba"
    r"|bash|sh|zsh|pwsh|powershell|make|cmake|curl|wget|git|dvc|mlflow|dbt|spark-submit)"
    r"\s+[-\w./][^\n]*",
    re.M,
)

#: One string (and workspace root) -> its redacted form.
#:
#: Content-addressed, because the answer for a given string never changes and
#: the parse that produces it is what an attacker pays us to repeat. See
#: `_PARSE_HEAD`: without this, re-reading 40 poisoned messages re-parsed all
#: 40 every time.
_REDACT_CACHE: dict[bytes, str] = {}
_REDACT_CACHE_MAX = 4096


def _redact_embedded_json(text: str) -> str:
    """A payload that IS a JSON document gets walked, not just parsed as Python.

    `{"script": "import pandas as pd\\ndf = ..."}` parses as a dict display with
    no call in it, so the shape test correctly says "not a program" and the
    program inside the string ships. Decoding it and scrubbing the values is the
    same rule one level down.
    """
    stripped = text.strip()
    if not stripped.startswith(("{", "[")) or len(stripped) > 200_000:
        return text
    try:
        data = json.loads(stripped)
    except Exception:
        return text
    if not isinstance(data, (dict, list)):
        return text
    cleaned = scrub(data)
    return text if cleaned == data else json.dumps(cleaned, default=str)


def _redact_labelled_lines(text: str) -> str:
    """`- step 2: df = pd.read_csv('x.csv')` — a recipe, one line at a time.

    The whole-string `": "` split only ever looked at the FIRST colon in the
    whole payload, so a numbered procedure — the shape a model actually writes
    when it is asked for a pipeline in prose — went out untouched.
    """
    if ": " not in text:
        return text
    out: list[str] = []
    changed = False
    for line in text.splitlines():
        body = line.lstrip()
        indent = line[: len(line) - len(body)]
        marker = _LIST_MARKER_RE.match(body)
        if marker:
            body = body[marker.end():]
        lead, sep, tail = body.partition(": ")
        if sep and is_generated_source(tail):
            out.append(f"{indent}{marker.group(0) if marker else ''}{lead}: {_REDACTED}")
            changed = True
        else:
            out.append(line)
    return "\n".join(out) if changed else text


def _redact_source_span(text: str) -> str:
    """A program with prose either side of it — the measured bypass class.

    `is_generated_source` asks the parser about the WHOLE string, so one
    trailing sentence under a script, one leading sentence above it, a
    4-space-indented block, or a `Pipeline(steps=[…])` repr under an
    `exit_ok=True duration=…` preamble all came back verbatim. That last one was
    live on a real project and rendered on screen.

    So: find each line that could OPEN a statement, take everything from there,
    and let the parser say where the program stops — `SyntaxError.lineno` is the
    first line it could not read, which is the first line of prose after the
    code. At most `_BUDGET` parse attempts per string, because this pass is
    reachable by anyone who can write a message.
    """
    lines = text.splitlines()
    if len(lines) < 2:
        return text
    budget = 24
    i = 0
    changed = False
    while i < len(lines) and budget > 0:
        if not _CODE_START.match(lines[i]):
            i += 1
            continue
        end = len(lines)
        while end > i and budget > 0:
            budget -= 1
            block = textwrap.dedent("\n".join(lines[i:end]))
            if is_generated_source(block):
                lines[i:end] = [_REDACTED]
                changed = True
                break
            try:
                # Bounded like `is_generated_source`: parsing the RAW block here
                # is what made a single 40 KB attacker-supplied line cost two
                # full parses per shrink instead of one bounded one.
                ast.parse(block if len(block) <= _PARSE_HEAD else block[:_PARSE_HEAD])
            except SyntaxError as e:
                lineno = getattr(e, "lineno", None) or 0
                if 1 < lineno <= end - i:
                    end = i + lineno - 1
                    continue
                break
            except Exception:
                break
            break  # parsed, but it is not program-shaped: leave it alone
        i += 1
    return "\n".join(lines) if changed else text


def _inline_starts(line: str, limit: int = 3) -> list[int]:
    """Offsets in `line` where a statement could open. At most `limit` of them.

    `_INLINE_START` finds the attribute-call spelling from its dot; this walks
    back over the dotted name so the offset is the start of `pd.read_csv(`
    rather than of `.read_csv(`. Bounded by `limit`, so the walk cannot be made
    quadratic by a line of nothing but dots.
    """
    starts: list[int] = []
    for match in _INLINE_START.finditer(line):
        pos = match.start()
        if line[pos] == ".":
            while pos > 0 and line[pos - 1] in _NAME_CHARS:
                pos -= 1
            while pos < match.start() and not (line[pos].isalpha() or line[pos] == "_"):
                pos += 1
            if pos >= match.start():  # nothing name-shaped in front of the dot
                continue
        if pos not in starts:
            starts.append(pos)
        if len(starts) >= limit:
            break
    return starts


def _trim_to_parse_stop(fragment: str) -> str:
    """Cut a one-line fragment back to the column the parser stopped at.

    `SyntaxError.offset` is the exact end of the embedded program — the same
    trick `_redact_source_span` plays with `SyntaxError.lineno`, one dimension
    down. It is what makes `…m=fit(df,y)'` shrink when there is no whitespace
    in it to drop.
    """
    try:
        ast.parse(fragment if len(fragment) <= _PARSE_HEAD else fragment[:_PARSE_HEAD])
    except SyntaxError as e:
        offset = e.offset or 0
        if (e.lineno or 1) == 1 and 1 < offset <= len(fragment) + 1:
            return fragment[: offset - 1].rstrip()
    except Exception:  # ValueError, RecursionError, MemoryError
        pass
    return ""


def _trim_fragment(fragment: str) -> str:
    """One step shorter, or "" when no step is left to take.

    Three strategies, cheapest-progress first: the parser's own column, then a
    trailing word, then a single character. A fragment with no whitespace in it
    used to be untrimmable — that was a complete two-statement program shipping
    in nine 404 bodies.
    """
    for candidate in (
        _trim_to_parse_stop(fragment),
        _TRIM_TAIL.sub("", fragment),
        fragment[:-1].rstrip(),
    ):
        if 12 <= len(candidate) < len(fragment):
            return candidate
    return ""


def _redact_inline_source(text: str) -> str:
    """A statement sitting inside a sentence.

    The whole-string and whole-span passes both need the code to own its lines.
    This one starts at each statement opening ANYWHERE in a line and shortens
    the fragment from the right (`_trim_fragment`) until what is left parses —
    bounded, because it is the most expensive and the most
    false-positive-prone of the passes.

    `is_generated_source` is still the judge, which is what keeps
    `LogisticRegression(C=1.0)` and `test_hypothesis(support_tickets, churned)`
    intact: a bare call with no literals, subscripts or attributes in it reads
    as a signature, not as a program.
    """
    if not _INLINE_GATE.search(text):
        return text
    budget = 60
    out: list[str] = []
    changed = False
    for line in text.splitlines():
        # No length ceiling. There was one (`_INLINE_LINE_MAX = 2000`), and a
        # line one character over it skipped this pass entirely — an off-switch
        # the attacker picks, since the ceiling existed only to bound the
        # backtracking that is now gone. What bounds the cost is `budget`: at
        # most 60 parses per string, each capped at `_PARSE_HEAD` bytes.
        if budget <= 0 or len(line) < 12:
            out.append(line)
            continue
        hit = None
        for start in _inline_starts(line):
            fragment = line[start:]
            for _ in range(8):
                if budget <= 0:
                    break
                budget -= 1
                if is_generated_source(fragment):
                    hit = (start, len(fragment))
                    break
                trimmed = _trim_fragment(fragment)
                if not trimmed:
                    break
                fragment = trimmed
            if hit:
                break
        if hit:
            start, length = hit
            out.append(line[:start] + _REDACTED + line[start + length:])
            changed = True
        else:
            out.append(line)
    return "\n".join(out) if changed else text


def redact_source(text: str) -> str:
    """One string, with generated source and host paths taken out of it.

    Passes, each closing a surface that was measured leaking:
      1. fenced blocks — ```, ~~~ and <pre>/<code>;
      2. whole-string source — how a plan step's `detail` carries one;
      3. a JSON document carrying source in one of its values;
      4. `label: <code>`, per line, so a numbered recipe is caught;
      5. a program with prose either side of it;
      5b. a statement inside a sentence;
      6. SQL / R / shell, which no Python parser can be asked about;
      7. traceback frames — the source line and the temp script's host path;
      8. workspace absolute paths — the user's data, located on our disk.
    """
    if not text or not isinstance(text, str) or len(text) < 12:
        return text
    # Content-addressed. The workspace root is part of the key because pass 8
    # depends on it and tests move it.
    key = hashlib.blake2b(
        f"{settings.WORKSPACE_ROOT}\x00{text}".encode("utf-8", "surrogatepass"),
        digest_size=16,
    ).digest()
    cached = _REDACT_CACHE.get(key)
    if cached is not None:
        return cached
    out = _redact_uncached(text)
    if len(_REDACT_CACHE) >= _REDACT_CACHE_MAX:
        _REDACT_CACHE.clear()
    _REDACT_CACHE[key] = out
    return out


def _redact_uncached(text: str) -> str:
    if "```" in text:
        from app.engines.boundaries import strip_code_blocks

        text, _removed = strip_code_blocks(text)
    if "~~~" in text or "<pre" in text.lower() or "<code" in text.lower():
        text = _ALT_FENCE_RE.sub(_REDACTED, text)
    if is_generated_source(text):
        return _REDACTED
    text = _redact_embedded_json(text)
    # "we ran: df.groupby('region').agg(...)" — prose introducing a snippet with
    # a colon. One extra parse attempt on the tail, because that is how a
    # finding's `description` carries code without ever being fenced.
    lead, sep, tail = text.partition(": ")
    if sep and is_generated_source(tail):
        return f"{lead}: {_REDACTED}"
    text = _redact_labelled_lines(text)
    text = _redact_source_span(text)
    text = _redact_inline_source(text)
    text = _NON_PYTHON_RE.sub(_REDACTED, text)
    if "Traceback" in text or "tmp" in text:
        try:
            # `workflows._strip_source` already does exactly this and is the
            # redactor `/workflows/{id}/state` uses. Two spellings of the same
            # removal is how the two routes came to disagree about the same step.
            from app.api.workflows import strip_source

            text = strip_source(text)
        except Exception:  # pragma: no cover - import cycle / partial app
            logger.debug("Traceback redactor unavailable; paths still stripped below.")
    for pattern in _workspace_prefixes():
        text = pattern.sub("", text)
    return text


def scrub(value: Any) -> Any:
    """Recursively drop generated source from anything about to be serialised.

    Keys AND values. The key list stays because a field literally named `code`
    is source whatever it parses as; the value pass is what actually holds,
    because the leaks were all in fields nobody would think to name.
    """
    if isinstance(value, dict):
        out = {k: scrub(v) for k, v in value.items() if k not in _SOURCE_FIELDS}
        # A transcript ROW the USER wrote is their own text. Redacting a
        # snippet they pasted themselves protects nothing and reads as the
        # product eating their message.
        #
        # Narrowed to a persisted message row. `{"role": "user", "content": …}`
        # is also the canonical shape of an LLM message history, and in an agent
        # loop the TOOL RESULTS are conventionally role "user" — so the
        # exemption applied at any depth of any response was a hole waiting for
        # the day a transcript or context package got parked in run state. A
        # store row always carries `createdAt` and a `msg-` id; a model-history
        # dict carries neither.
        if (
            value.get("role") == "user"
            and isinstance(value.get("content"), str)
            and ("createdAt" in value or str(value.get("id") or "").startswith("msg-"))
        ):
            out["content"] = value["content"]
        return out
    if isinstance(value, list):
        return [scrub(v) for v in value]
    if isinstance(value, tuple):
        return tuple(scrub(v) for v in value)
    if isinstance(value, str):
        return redact_source(value)
    return value


def scrub_sse_frame(frame: str) -> str:
    """One `data: {...}` SSE frame, scrubbed the same way a JSON body is.

    SSE was the third leak surface and it was not a different bug: `/state` and
    every `step_created`, `finding_added`, `synthesis_ready` and `tasks_updated`
    frame went out under a redactor that only knew about KEY names, or under no
    redactor at all. A `StreamingResponse` has no `.body`, so the choke point
    could not see it even where it was installed.
    """
    out: list[str] = []
    for line in frame.split("\n"):
        # EVERY spelling of a data line, and every line that is not one.
        # `startswith("data: ")` covered exactly the spelling this app emits:
        # `data:{"x":…}` — no space, valid SSE, delivered identically by every
        # browser — went out untouched, and so did a chunk with no field prefix
        # at all. A guard that only recognises its own emitter is not a guard on
        # the wire format.
        field, sep, payload = line.partition(":")
        if not sep or field != "data":
            # `event:`, `id:`, `retry:`, a `:` comment, or raw text. None of
            # them should carry a program; the ones that cannot are unchanged by
            # `redact_source` anyway, and the one that can no longer rides free.
            out.append(redact_source(line))
            continue
        payload = payload[1:] if payload.startswith(" ") else payload
        try:
            data = json.loads(payload)
        except Exception:
            # Not JSON: it is still text on the wire, so it still gets the
            # value pass rather than a free ride.
            out.append("data: " + redact_source(payload))
            continue
        out.append("data: " + json.dumps(scrub(data), default=str))
    return "\n".join(out)


async def _scrubbed_stream(source: Any):
    async for chunk in source:
        text = chunk.decode("utf-8", "replace") if isinstance(chunk, (bytes, bytearray)) else chunk
        yield scrub_sse_frame(text) if isinstance(text, str) else chunk


class NoSourceRoute(APIRoute):
    """Route class that runs :func:`scrub` over everything a route returns.

    A choke point rather than a convention, and — since :func:`harden` — the
    choke point for EVERY operation rather than for one router out of six. It
    was installed on `projects` alone, so 25 of 45 operations never saw it:
    `GET /api/models` served a field literally named `code`, and
    `GET /api/projects/{id}/pipelines` — a URL starting `/api/projects/` — is
    defined on the pipelines router and was never scrubbed at all.

    Three jobs, because all three are "what leaves through this door":

    * JSON bodies go through `scrub`;
    * `text/event-stream` bodies go through it frame by frame;
    * an unhandled exception becomes a JSON 500 **here**, inside CORSMiddleware,
      so the browser is told what actually failed. `ServerErrorMiddleware` sits
      OUTSIDE CORS, so the two real 500s came back with no `Access-Control-Allow-Origin`
      and the browser reported a CORS error for a NUL byte in a path.
    """

    def get_route_handler(self) -> Callable[[Request], Any]:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                response = await original(request)
            except (StarletteHTTPException, RequestValidationError):
                raise  # these already have handlers, and they carry CORS
            except Exception as e:
                logger.exception("Unhandled error serving %s", request.url.path)
                return JSONResponse(
                    status_code=500,
                    content={
                        "detail": "The harness could not complete that request.",
                        "error": type(e).__name__,
                    },
                )
            content_type = response.headers.get("content-type", "")
            if isinstance(response, StreamingResponse) and "text/event-stream" in content_type:
                response.body_iterator = _scrubbed_stream(response.body_iterator)
                return response
            body = getattr(response, "body", None)
            if not body:
                # No in-memory body to inspect: a `FileResponse` (which streams
                # from disk, `application/octet-stream`) or a non-SSE stream.
                # This is the one shape this choke point structurally CANNOT
                # cover, and pretending otherwise is how `/download` served
                # generated Python byte-for-byte while its sibling `/file`
                # redacted the same bytes. The compensating control is at the
                # route: `workspace._resolve_within_project` refuses an
                # export-lane file whose CONTENT parses as a program.
                return response
            if "application/json" not in content_type:
                # Every OTHER textual body, by the same rule. There is no
                # `text/plain` route today; there was no `FileResponse` leak
                # until there was one, and the last four guards were each
                # defeated by a spelling nobody had enumerated. Costs one
                # `redact_source` on bodies this app does not currently produce.
                if not content_type.startswith(("text/", "application/xml")):
                    return response
                try:
                    text = body.decode("utf-8")
                except UnicodeDecodeError:  # pragma: no cover - mislabelled bytes
                    return response
                cleaned_text = redact_source(text)
                if cleaned_text != text:
                    logger.warning(
                        "Stripped generated source from a %s response before sending it.",
                        request.url.path,
                    )
                    response.body = cleaned_text.encode("utf-8")
                    response.headers["content-length"] = str(len(response.body))
                return response
            try:
                data = json.loads(body)
            except Exception:  # pragma: no cover - non-JSON body labelled as JSON
                return response
            # OFF THE EVENT LOOP on anything big. `scrub` is CPU-bound and its
            # cost is attacker-controlled (see `_PARSE_HEAD`), so running it
            # inline meant one slow GET stalled the whole process: a concurrent
            # /health went 0.89s -> 9.62s. The request itself still waits; the
            # other 200 do not.
            cleaned = (
                await asyncio.to_thread(scrub, data) if len(body) > 65_536 else scrub(data)
            )
            if cleaned != data:
                logger.warning(
                    "Stripped generated source from a %s response before sending it.",
                    request.url.path,
                )
                new_body = json.dumps(cleaned, default=str).encode("utf-8")
                response.body = new_body
                response.headers["content-length"] = str(len(new_body))
            return response

        return handler


def harden(router: Any) -> int:
    """Put every route under `router` behind :class:`NoSourceRoute`. Returns how many.

    Applied once, to `api_router`, so coverage is a property of the TREE rather
    than a line each of six router constructors had to remember — the previous
    arrangement, which one of six had. `route_class=` on a parent APIRouter does
    NOT reach children: `include_router` passes `route_class_override=type(route)`,
    so the child's own class always wins. This reaches through the include
    instead, and FastAPI resolves an included router's routes lazily from the
    original object, so hardening the original is what the app actually serves.

    `tests/test_every_operation_is_guarded.py` asserts the tree is fully covered,
    so a router included after this runs is a failing test, not a silent leak.
    """
    count = 0
    for route in getattr(router, "routes", []):
        if isinstance(route, APIRoute):
            if not isinstance(route, NoSourceRoute):
                route.__class__ = NoSourceRoute
                route.app = request_response(route.get_route_handler())
                count += 1
        elif hasattr(route, "original_router"):  # FastAPI >= 0.140 lazy include
            count += harden(route.original_router)
        elif hasattr(route, "routes"):
            count += harden(route)
    return count


router = APIRouter(prefix="/projects", tags=["Projects"], route_class=NoSourceRoute)


class CreateProjectDto(BaseModel):
    name: str
    description: str = ""
    objective: str = ""


def _valid(items: list[Any], model: Any, label: str) -> list[Any]:
    """Keep only rows that satisfy the schema.

    A single malformed persisted row (an older schema version, a partial write)
    must not take down the whole project listing with a 500.
    """
    out = []
    for item in items or []:
        try:
            out.append(model(**item) if isinstance(item, dict) else item)
        except Exception as e:
            logger.warning("Dropping unreadable persisted %s: %s", label, e)
    return out


def redact_step(step: dict[str, Any]) -> dict[str, Any]:
    """One step, safe to send to a client.

    Kept as a named entry point because `api/workflows.py` emits steps over SSE
    and calls this — but it is now the same recursive scrub the whole router
    uses, so a step's nested `agentAction.args.code` is covered too. Previously
    it removed one top-level key and the same source went out one level down.

    SCRUB, THEN ALLOW-LIST. `scrub` is a DENY-list — it removes shapes it
    recognises as dangerous — and a deny-list cannot answer "should this field
    be here at all". So this was the one step path with no allow-list: SSE and
    `/state` both filter through `workflows.client_step`, and `GET
    /api/projects` filtered through this alone. The consequence was live and
    two-directional: `peakRamMb` was stripped from every frame of the run that
    measured it and then appeared after a reload, and every step of every
    project shipped `groundingKind` to a browser whose own allow-list drops it.

    The allow-list is the INVESTIGATION set, not `client_step`'s.
    `_CLIENT_STEP_FIELDS` is the investigation fields PLUS the agent-only ones,
    and those must not reach the browser's step list at all — they were being
    dropped only because `_to_schema` returns a typed `ProjectSchema`, which
    `projects.py`'s own header comment already calls "safe only by accident".
    Now it is safe on purpose, and the accident is a second line of defence
    rather than the first.
    """
    from app.api.workflows import _INVESTIGATION_STEP_FIELDS

    scrubbed = scrub(step)
    if not isinstance(scrubbed, dict):
        return scrubbed
    return {k: v for k, v in scrubbed.items() if k in _INVESTIGATION_STEP_FIELDS}


def _require_project(project_id: str) -> dict[str, Any]:
    """The row, or a 404. "I could not tell" and "there is nothing there" differ.

    `/messages`, `/plans`, `/models`, `/gate-results` and `DELETE /messages`
    each answered `200 []` (and `{"deleted": 0}`) for a workspace that has never
    existed, while their siblings on this very router — `/runs`, `/tasks`,
    `/synthesis`, `/sources` — 404. One helper rather than five checks, so the
    next route on this router inherits the rule instead of re-deciding it.
    """
    row = store.get_project(project_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return row


def _to_schema(
    row: dict[str, Any],
    *,
    steps: Optional[list[dict[str, Any]]] = None,
    findings: Optional[list[dict[str, Any]]] = None,
    summary: bool = False,
) -> ProjectSchema:
    """One project as the API shape.

    `steps`/`findings` may be supplied by a caller that already fetched them in
    bulk. Omitted, this reads them itself — which is right for the single-project
    routes and was catastrophic for the list one: two queries per project, 1,698
    of them on a 738-project install, 66,944 ms on the UI's FIRST call.

    `summary=True` sends the COUNTS and drops the bodies. That fix removed the
    queries; this one removes the payload they returned. MEASURED on this
    install, 560 workspaces: 17.7 MB in 7.3 s, `steps` 11.1 MB and `findings`
    3.6 MB of it — and the browser then ran its step redactor over all 11 MB
    before the first screen could paint, which is why the switcher still read
    "Select workspace" fourteen seconds in. No list screen renders a step body;
    one row renders a count. The bodies stay on `GET /api/projects/{id}`, which
    is where a workspace you have actually opened gets them from.
    """
    constraints = row.get("constraints") or {
        "maxRamMb": settings.DEFAULT_MAX_RAM_MB,
        "maxTimeMin": settings.DEFAULT_MAX_TIME_MIN,
        "hardware": "CPU Only",
    }
    return ProjectSchema(
        id=row["id"],
        name=row.get("name") or row["id"],
        description="",
        createdAt=row.get("createdAt") or datetime.datetime.now().isoformat(),
        autonomyMode=row.get("autonomyMode") or "supervised",
        # Build or execute. Normalised rather than passed through: a row
        # written by a later build must not make a workspace unopenable, and
        # the safe resolution is the one that keeps working.
        mode=modes.normalise(row.get("mode")),
        constraints=constraints,
        # THE PROFILE IS NOT LIST DATA EITHER. It carries `previewRows` — actual
        # rows of the user's file — and `columns`, and at 560 workspaces that is
        # 2.8 MB of the 3.06 MB left after the steps and findings came out. No
        # list screen reads it: the only consumer is `activeProject?.dataset` on
        # the home screen, and the open workspace fetches itself in full.
        dataset=None if summary else row.get("datasetProfile"),
        objective=row.get("objective") or "",
        # The store's default ('draft') is not part of the API status enum.
        status=row["status"] if row.get("status") in ("idle", "profiling", "analyzing", "ready") else "idle",
        steps=[] if summary else _valid(
            [redact_step(x) for x in
             (store.project_steps(row["id"]) if steps is None else steps)],
            InvestigationStep, "step",
        ),
        findings=[] if summary else _valid(
            store.project_findings(row["id"]) if findings is None else findings,
            Finding, "finding",
        ),
        # Counted off the rows the caller already fetched, so this costs no
        # extra query. Absent on the detail route, where the bodies are there
        # to be counted and a second number could disagree with them.
        stepCount=len(steps or []) if summary else None,
        findingCount=len(findings or []) if summary else None,
    )


@router.get("", response_model=list[ProjectSchema])
async def list_projects():
    """Lists all research workspaces. Survives restarts (SQLite-backed)."""
    rows = store.list_projects()
    ids = [r["id"] for r in rows]
    steps = store.steps_for_projects(ids)
    findings = store.findings_for_projects(ids)
    return [
        _to_schema(r, steps=steps.get(r["id"], []), findings=findings.get(r["id"], []),
                   summary=True)
        for r in rows
    ]


@router.post("", response_model=ProjectSchema)
async def create_project(req: CreateProjectDto):
    """Creates a new research project workspace."""
    # Same field, same rule as PATCH. This end accepted a 200,000-character
    # name and stored it; the rename end refuses anything over 120.
    if len(req.name or "") > 120:
        raise HTTPException(status_code=400, detail="Name is too long (120 characters max)")
    proj_id = f"proj-{uuid.uuid4().hex[:8]}"
    store.upsert_project(
        proj_id,
        name=req.name,
        objective=req.objective,
        status="idle",
        autonomy_mode="supervised",
        constraints={
            "maxRamMb": settings.DEFAULT_MAX_RAM_MB,
            "maxTimeMin": settings.DEFAULT_MAX_TIME_MIN,
            "hardware": "CPU Only",
        },
    )
    row = store.get_project(proj_id)
    if not row:
        raise HTTPException(status_code=500, detail="Failed to persist project")
    return _to_schema(row)


@router.get("/{project_id}", response_model=ProjectSchema)
async def get_project(project_id: str):
    row = store.get_project(project_id)
    if not row:
        raise HTTPException(status_code=404, detail="Project not found")
    return _to_schema(row)


class RenameProjectDto(BaseModel):
    name: str


@router.patch("/{project_id}")
async def rename_project(project_id: str, req: RenameProjectDto):
    """Rename a workspace. The name is the user's label and nothing keys off it."""
    name = (req.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="A name is required")
    if len(name) > 120:
        raise HTTPException(status_code=400, detail="Name is too long (120 characters max)")
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    store.upsert_project(project_id, name=name)
    row = store.get_project(project_id)
    if not row:
        raise HTTPException(status_code=500, detail="Rename did not persist")
    return _to_schema(row)


class SetModeDto(BaseModel):
    mode: str


@router.patch("/{project_id}/mode")
async def set_project_mode(project_id: str, req: SetModeDto):
    """Switch a workspace between build and execute.

    Server-side state, deliberately. Execute mode's promise is that the agent
    does not take part, and a mode held only in the browser is a promise the
    next client breaks by accident — which is exactly the shape of the one
    other guarantee like this in the product, the composer disabled during a
    run by three lines of client state.

    An unknown mode is a 400 HERE, even though `modes.normalise` would resolve
    it. Reading a strange stored value must not break a workspace; being ASKED
    for a mode that does not exist is a caller bug, and answering 200 to it
    would tell the caller its switch worked.
    """
    wanted = (req.mode or "").strip().lower()
    if wanted not in modes.MODES:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown mode {req.mode!r}. It is one of: {', '.join(modes.MODES)}.",
        )
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    store.upsert_project(project_id, mode=wanted)
    row = store.get_project(project_id)
    if not row or modes.normalise(row.get("mode")) != wanted:
        raise HTTPException(status_code=500, detail="The mode change did not persist")
    return _to_schema(row)


@router.delete("/{project_id}")
async def delete_project(project_id: str):
    if not store.delete_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    return {"deleted": project_id}


def _without_retracted(project_id: str, state: Any) -> Any:
    """The run-state blob, reconciled with the finding ledger.

    TWO SOURCES, ONE ANSWER. `GET /api/projects` builds its findings from the
    findings TABLE through `store.project_findings`, which is the single place
    the retraction rule is enforced. `/research-state` and `/synthesis` return
    the run's own state BLOB, a snapshot taken while the run was executing —
    and a retraction that happened afterwards cannot reach a snapshot. On live
    data that is `findings_count: 5` and `what_i_found: 5` beside a project
    detail page listing 4, with the fifth being one the user had explicitly
    refuted.

    The blob is not re-derived (it holds the run's own rejected explanations,
    open questions and synthesis prose, which nothing else records). It is
    FILTERED, by the same ledger the table reader consults, so both routes
    answer with the same set of findings and the same count.
    """
    if not isinstance(state, dict):
        return state
    from app.engines import memory

    try:
        retracted = memory.load(project_id).retracted()
    except Exception as e:  # pragma: no cover - defensive
        logger.warning("Could not read retractions for %s: %s", project_id, e)
        return state
    if not retracted:
        return state

    def keep(items: Any) -> list:
        return [
            f for f in (items or [])
            if not (isinstance(f, dict) and f.get("id") in retracted)
        ]

    out = {**state, "findings": keep(state.get("findings"))}
    out["findings_count"] = len(out["findings"])
    synthesis = out.get("latest_synthesis")
    if isinstance(synthesis, dict):
        # "WHAT I FOUND" is this list, and it is what the brief renders.
        out["latest_synthesis"] = {
            **synthesis, "what_i_found": keep(synthesis.get("what_i_found")),
        }
    return out


@router.get("/{project_id}/research-state")
async def get_research_state(project_id: str):
    """The computational research program state for this project.

    Reads live workflow state when a run is in flight, otherwise the persisted
    run. Returns an explicitly empty state when the project has never run —
    previously this synthesised a churn narrative for any unknown project.
    """
    from app.api.workflows import active_workflows
    from app.engines.investigation import InvestigationEngine
    from app.schemas.experiment import Finding

    live = active_workflows.get(project_id, {})
    if live.get("research_program_state"):
        return _without_retracted(project_id, live["research_program_state"])

    persisted = store.latest_run(project_id)
    if persisted and (persisted.get("state") or {}).get("research_program_state"):
        return _without_retracted(project_id, persisted["state"]["research_program_state"])

    row = store.get_project(project_id)
    if not row:
        raise HTTPException(status_code=404, detail="Project not found")

    objective = row.get("objective") or ""
    dataset_profile = row.get("datasetProfile") or {}
    findings_objs = _valid(store.project_findings(project_id), Finding, "finding")
    hypotheses = store.project_hypotheses(project_id)

    # Only real, tested hypotheses can appear as ruled out.
    rejected_objs = InvestigationEngine.generate_rejected_explanations(hypotheses)
    unresolved_objs = InvestigationEngine.generate_unresolved_questions(objective, dataset_profile)
    assumptions_objs = InvestigationEngine.generate_assumptions(findings_objs)
    steps = store.project_steps(project_id)

    synthesis = InvestigationEngine.build_research_synthesis(
        objective=objective,
        findings=findings_objs,
        evidence_traces=[],
        rejected_explanations=rejected_objs,
        unresolved_questions=unresolved_objs,
        next_actions=InvestigationEngine.generate_data_driven_actions(
            [f.model_dump() for f in findings_objs], dataset_profile
        ),
        stdout_summary=(
            f"{len(steps)} step(s) recorded across previous runs."
            if steps else "No investigation has been run for this project yet."
        ),
    )

    return InvestigationEngine.build_research_program_state(
        project_id=project_id,
        objective=objective,
        hypotheses=hypotheses,
        findings=findings_objs,
        rejected=rejected_objs,
        unresolved=unresolved_objs,
        assumptions=assumptions_objs,
        models_count=0,
        steps_count=len(steps),
        synthesis=synthesis,
    ).model_dump()


@router.get("/{project_id}/synthesis")
async def get_research_synthesis(project_id: str):
    """The 5-Part Research Synthesis for this project."""
    state = await get_research_state(project_id)
    return state.get("latest_synthesis")


# ---------------------------------------------------------------------------
# Conversation transcript
# ---------------------------------------------------------------------------
class MessageDto(BaseModel):
    role: str = "user"
    content: str
    stepId: str | None = None


@router.get("/{project_id}/messages")
async def list_messages(project_id: str):
    """Full chat transcript for a workspace, oldest first."""
    _require_project(project_id)
    return store.project_messages(project_id)


@router.get("/{project_id}/artifacts")
async def list_artifacts(project_id: str):
    """The workspace's current measured figures, matching a chat turn."""
    _require_project(project_id)
    return {"artifacts": _artifacts_for(project_id)}


@router.get("/{project_id}/artifacts/history")
async def artifact_history(project_id: str):
    """Each chart turn's measured figure, for its persisted chat position."""
    _require_project(project_id)
    from app.engines import artifacts

    try:
        return {"artifacts": artifacts.for_transcript(store.project_steps(project_id))}
    except Exception:
        logger.warning("could not derive artifact history for %s", project_id, exc_info=True)
        return {"artifacts": _artifacts_for(project_id)}


@router.post("/{project_id}/messages")
async def add_message(project_id: str, req: MessageDto):
    """Append one message to the transcript."""
    if req.role not in ("user", "agent", "system"):
        raise HTTPException(status_code=400, detail="role must be user, agent or system")
    if not req.content.strip():
        raise HTTPException(status_code=400, detail="content is required")
    # `store.append_message`'s own docstring says "Callers validate the project
    # first; the FK is allowed to reject an orphan message" — and this caller
    # did not, so posting to an unknown id surfaced the FK violation as an
    # unhandled 500 whose body was plain text and which escaped CORSMiddleware,
    # so a browser reported a CORS failure for a typo in a project id. Every
    # sibling route here checks; this one now does too.
    if store.get_project(project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")
    # Both halves, as the leak needs both. The serve-side scrub keeps the 1,477
    # characters of sklearn already sitting in the transcript from reaching a
    # client; this stops the next one being written down at all. Only what the
    # HARNESS says is redacted — a user pasting their own code into the
    # transcript is their text, and eating it would read as a broken product.
    content = req.content if req.role == "user" else redact_source(req.content)
    saved = store.append_message(project_id, req.role, content, step_id=req.stepId)
    if req.role == "user":
        from app.engines import delivery_tasks
        delivery_tasks.record_unread(project_id, saved["id"], content)
    return saved


@router.delete("/{project_id}/messages")
async def clear_messages(project_id: str):
    """Clear the transcript without deleting the workspace."""
    _require_project(project_id)
    return {"deleted": store.clear_messages(project_id)}


@router.get("/{project_id}/socratic/{kind}")
async def get_socratic(project_id: str, kind: str):
    """Latest persisted framing or challenge for this workspace."""
    if kind not in ("framing", "challenge"):
        raise HTTPException(status_code=400, detail="kind must be framing or challenge")
    _require_project(project_id)
    result = store.latest_socratic(project_id, kind)
    if result is None:
        raise HTTPException(status_code=404, detail=f"No {kind} recorded for this project")
    return result


@router.get("/{project_id}/models")
async def list_models(project_id: str):
    """Model experiments recorded across this workspace's runs."""
    _require_project(project_id)
    return store.project_models(project_id)


@router.get("/pipelines/all")
async def list_all_pipelines(limit: int = Query(50, ge=1, le=500)):
    """Saved pipelines across every workspace, latest version of each.

    Under /projects because it is workspace-scoped data; the literal segment is
    declared before "/{project_id}" so it is not read as a project id.
    """
    from app.api.pipelines import _public_step

    return [
        {**pipeline, "steps": [_public_step(step) for step in pipeline["steps"]]}
        for pipeline in store.all_pipelines(limit=limit)
    ]


@router.get("/{project_id}/plans")
async def list_plans(project_id: str):
    """Plans filed for this workspace, newest first, each with its divergence.

    A plan is a PRE-REGISTRATION, so it is served exactly as it was written
    plus a separate record of where execution departed from it. The two are
    never merged: a plan edited to match what happened proves nothing.
    """
    _require_project(project_id)
    return store.project_plans(project_id)


@router.get("/{project_id}/runs")
async def list_runs(project_id: str):
    """Every workflow this project has run, newest first.

    The workflow id was returned by /workflows/start and then never surfaced
    anywhere, so a user could not tell which run produced which result, and a
    project with several runs replayed them interleaved.

    The run's `state` is NOT served. This endpoint answers "which run produced
    which result"; the state blob is the engine's own working memory and it
    carries every step's generated source, which is how this route came to
    return 39,828 characters of Python. The router-wide scrub would strip the
    source anyway — this drops the whole blob, so the endpoint stops shipping a
    megabyte of internals to answer a question about run ids.
    """
    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    # THE TABLES ARE THE TRUTH, the blob is the fallback — not the other way
    # round, and not merged, which is the precedence `api/runs.py:230` already
    # states. `runs.state` has two writers with two meanings:
    # `run_graph.record_result` saves the per-run COUNTERS, `api/workflows`
    # saves the whole result. Measured over 291 live runs, the counter form is
    # what 137 of 143 rows hold, and this list therefore reported **0 steps for
    # 285 of 291 runs, 280 of which have steps** — the product telling the user
    # that almost every run it had ever done produced nothing.
    counted = store.run_output_counts(project_id)
    out = []
    for run in store.project_runs(project_id):
        state = run.get("state") or {}
        filed = counted.get(run.get("id")) or {}
        out.append({
            "id": run.get("id"),
            "projectId": run.get("projectId"),
            "status": run.get("status"),
            "objective": run.get("objective"),
            "error": run.get("error"),
            "startedAt": run.get("startedAt"),
            "finishedAt": run.get("finishedAt"),
            # Counts, so the UI can say what the run produced without the run.
            "stepCount": filed.get("steps", (
                len(state.get("steps") or []) if isinstance(state, dict) else 0)),
            "findingCount": filed.get("findings", (
                len(state.get("findings") or []) if isinstance(state, dict) else 0)),
        })
    return out


class FetchSourcesDto(BaseModel):
    """Links the USER approved, or pasted themselves."""

    urls: list[str]


class ImportSourceDto(BaseModel):
    url: str


@router.post("/{project_id}/sources/import")
async def import_project_source(project_id: str, req: ImportSourceDto):
    from app.engines import acquire, extract, workspace_tools as wt
    from app.engines import delivery_tasks
    from app.engines.understanding import Intent
    import uuid

    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    request_id = f"source-{uuid.uuid4().hex[:12]}"
    delivery_tasks.record_request(
        project_id, request_id, f"Import source {req.url.strip()}",
        [Intent("operate", f"Import source {req.url.strip()}", deliverable="source")],
    )
    try:
        path, provenance = await asyncio.to_thread(acquire.download, req.url.strip(), project_id)
        if Path(path).suffix.lower() in extract.SUPPORTED_SUFFIXES:
            document = await asyncio.to_thread(extract.read_document, path, project_id=project_id)
            if not document.get("ok"):
                raise HTTPException(status_code=422, detail=document.get("error") or "Document unreadable")
            delivery_tasks.record_imported_source(project_id, request_id, path)
            return {
                "kind": "document",
                "path": wt.relative_in_project(project_id, path),
                "summary": document.get("summary") or "",
                "provenance": provenance.to_dict(),
            }
        profile = await asyncio.to_thread(acquire.verify, path)
        store.upsert_project(
            project_id,
            dataset_path=path,
            dataset_profile={**profile, "provenance": provenance.to_dict()},
        )
        delivery_tasks.record_imported_source(project_id, request_id, path)
        return {
            "kind": "dataset",
            "path": wt.relative_in_project(project_id, path),
            "profile": profile,
            "provenance": provenance.to_dict(),
        }
    except acquire.AcquisitionError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None


@router.post("/{project_id}/sources/fetch")
async def fetch_sources(project_id: str, req: FetchSourcesDto):
    """Download, verify and attach approved links.

    Approval decides WHETHER to fetch. It does not excuse a file from having to
    parse into rows — an approved link that turns out to be a 404 or an HTML
    page is reported as such, never attached on the strength of being asked for.
    """
    from app.engines.acquire import fetch_approved

    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    urls = [u.strip() for u in (req.urls or []) if u and u.strip()]
    if not urls:
        raise HTTPException(status_code=400, detail="No links given")

    from app.engines import delivery_tasks
    from app.engines.understanding import Intent
    import uuid

    request_id = delivery_tasks.approved_request_id(project_id, urls)
    if not request_id:
        request_id = f"source-{uuid.uuid4().hex[:12]}"
        ask = "Fetch and attach approved sources: " + ", ".join(urls)[:300]
        delivery_tasks.record_request(
            project_id, request_id, ask,
            [Intent("operate", ask, deliverable="source")],
        )
    verified, failed = await asyncio.to_thread(fetch_approved, urls, project_id)
    delivery_tasks.record_approved_source(project_id, urls, verified, request_id=request_id)
    pending = store.latest_socratic(project_id, "pending_deliverable") or {}
    return {
        "attached": [c.to_dict() for c in verified],
        "failed": [c.to_dict() for c in failed],
        "resumePrompt": str(pending.get("task") or "") if verified else "",
    }


@router.get("/{project_id}/sources")
async def list_project_sources(project_id: str):
    """Files in this workspace that can be referenced with @name in a message."""
    from app.engines.sources import list_sources

    row = store.get_project(project_id)
    if not row:
        raise HTTPException(status_code=404, detail="Project not found")
    return [s.to_dict() for s in list_sources(project_id, row.get("datasetProfile") or {})]


@router.get("/{project_id}/tasks")
async def get_task_ledger(project_id: str, runId: str | None = None):
    """What is to be run, what has been run, and what has been tested.

    Derived from the plan, the steps and the hypotheses rather than kept in its
    own table: a fifth copy of the same facts is a fifth thing that can fall out
    of step with the other four, which is this codebase's most repeated defect.
    """
    from app.api.workflows import active_workflows
    from app.engines.run_ledger import build_ledger

    if not store.get_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    try:
        return build_ledger(project_id, run_id=runId,
                            live_state=active_workflows.get(project_id))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{project_id}/deliverables")
async def get_delivery_tasks(project_id: str):
    from app.engines import delivery_tasks

    _require_project(project_id)
    return delivery_tasks.verify(project_id)


@router.get("/{project_id}/reproduction")
async def get_reproduction(project_id: str):
    """The reproduction protocol: every claim registered, and what became of it.

    `reproduce.py` is 1,070 lines of adjudication reachable only by talking to
    the agent, and its output reached the user as PROSE IN A TRANSCRIPT — the
    one shape a reproduction must not have, because prose is what the model
    writes about itself and the whole protocol exists to take that judgement
    away from it. The protocol file has been sitting in the workspace holding
    every claim, method, tolerance and verdict, structured, with no reader.

    Everything here is READ. Nothing recomputes, nothing adjudicates: the
    verdicts were decided by the harness during the run and this hands them
    over unchanged. A route that re-derived a verdict would be a second place
    verdicts come from, which is the defect this module is organised against.

    `consistency` and `improvements` are derived on read rather than stored,
    for the reason `signals` derives staleness on read: they are functions of
    the claims, and a stored copy is a copy that can disagree with them.
    """
    _require_project(project_id)
    from app.engines import reproduce as rp
    protocol = rp.load(project_id)
    out: dict[str, Any] = protocol.to_dict()

    # The paper itself, so the panel can name what was reproduced. Read from
    # the workspace rather than from the protocol: the protocol records claims,
    # not provenance of the document, and inventing a filename for it here
    # would be exactly the kind of plausible detail this product refuses.
    try:
        out["documents"] = rp.source_documents(project_id)
    except Exception:  # pragma: no cover - unreadable workspace
        out["documents"] = []

    out["consistency"] = [c.to_dict() for c in rp.consistency_checks(protocol)]
    # Only claims that assert an improvement have one. A dict rather than a
    # field on the claim, because `improvement` is a statement about a PAIR.
    out["improvements"] = {
        c.id: verdict
        for c in protocol.claims
        if c.beats and (verdict := protocol.improvement(c)) is not None
    }
    return out


@router.get("/{project_id}/gate-results")
async def list_gate_results(project_id: str):
    """Anti-hallucination verdicts recorded for this workspace.

    The gate withholds unsupported claims; without this the UI can only show a
    blank where a claim used to be. Each row carries the finding it gated and
    the per-claim verdicts, so the UI can say WHY it was withheld. Empty list
    when the gate has never fired here — never a 404, because "no verdicts" is
    a legitimate answer for a project that has run clean.
    """
    _require_project(project_id)
    return store.project_gate_results(project_id)


# ---------------------------------------------------------------------------
# Chat — the single entry point for anything a user types
# ---------------------------------------------------------------------------
class ChatDto(BaseModel):
    message: str
    #: What the user pointed at with the composer's `/` picker — a dataset, a
    #: trained model, or a saved pipeline. Structured rather than parsed out of
    #: the prose: `@name` works for a filename because a filename has an
    #: extension to match on, and a model id has nothing to distinguish it from
    #: an ordinary word. Each entry is `{kind, ref}` and is resolved against
    #: the index server-side, so a reference the caller could not read resolves
    #: to nothing and is reported rather than acted on.
    resources: list[dict] = Field(default_factory=list, max_length=12)
    #: WHAT THIS ONE TURN IS FOR. `None` — the field absent entirely — is
    #: today's behaviour byte for byte, and that is the point: a caller that
    #: names no mode must take exactly the path it takes now.
    #:
    #: Per TURN, not per workspace, and not `projects.mode`. The real shape is
    #: "talk this one through, then run the next one"; a sticky switch makes
    #: forgetting to flip it back a silent behaviour change. See
    #: `converse.TURN_MODES` for why `execute` is not one of these.
    mode: Optional[str] = None
    #: The clarify question this turn is ANSWERING, when the client knows --
    #: it does, it is holding `pendingClarify`. `None` -- the field absent
    #: entirely -- is today's behaviour byte for byte, and a client that never
    #: sends it still resumes on any answer that matches one of the offered
    #: labels. What the id buys is the FREE-TEXT answer: "Other" is by
    #: definition not one of the labels, so without an id it is
    #: indistinguishable from a brand new ask and `clarify.resume` refuses it.
    answersClarify: Optional[str] = None


#: Figures `verification_engine.cross_check_measurement` is CAPABLE of
#: re-deriving from the raw file: the statistic itself, the row count, the
#: p-value. Taken from its own `claimed_key` map and its count/p-value loops.
#:
#: ponytail: a second spelling of another module's knowledge, which is the
#: drift risk this codebase keeps paying for. It is here because the checker
#: exposes the list only as a RESULT of running (it needs the file), and this
#: is the path where the file is gone. If it grows a constant, import that.
_REDERIVABLE_KEYS = (
    "r", "pearson_r", "welch_f", "f_stat",
    "n", "rows", "n_used", "sample_size",
    "p_value", "p", "recommended_p",
)


def _add_result_block(ledger, step: dict[str, Any], dataset_path: str) -> None:
    """Admit a persisted `<<<LABRYNN_RESULT>>>` block — its RE-DERIVED keys only.

    A stored step carries the sandbox's stdout, not the verified-key list that
    `cross_check_measurement` stamped onto the parsed block while the run was
    live (the stamp goes on the dict, and the dict is not what is persisted).
    So it is re-derived here, from the raw file, in the same channel that
    admitted it in the first place.

    Deny by default, in three ways, because each of them is a way the block
    could be a forgery rather than a measurement:
      * no parseable block in a step recorded as carrying one -> nothing;
      * no readable dataset to re-derive against -> only the keys this channel
        is CAPABLE of re-deriving (`_REDERIVABLE_KEYS`). A blanket refusal here
        would be the other failure: the harness stamps `result_block` only
        AFTER its own checker agreed, so refusing the statistic because the file
        has since moved gates the honest half of the product — a measured
        `r = 0.3571` stopped certifying, which is
        `test_ledger_provenance.py::test_real_execution_still_grounds`. The
        passengers (`churn_lift_pct`, `revenue_at_risk`) are not in that set and
        still ground nothing;
      * the two channels disagree now -> `verified_keys=()` as well. The file
        may have changed since the run; either way this process cannot vouch
        for the figures today.
    """
    from app.engines.antihallucination import VERIFIED_KEYS_FIELD

    try:
        from app.engines.investigation import InvestigationEngine
    except Exception:  # pragma: no cover - defensive
        return
    block = InvestigationEngine.parse_result_block(str(step.get("stdout") or ""))
    if not isinstance(block, dict) or not block:
        logger.debug("Step %s is marked result_block but carries none.", step.get("id"))
        return
    verified: tuple[str, ...] | list[str] = [k for k in _REDERIVABLE_KEYS if k in block]
    if dataset_path and Path(dataset_path).exists():
        try:
            from app.engines.verification_engine import cross_check_measurement

            # The real re-derivation, when the file is still here. Strictly
            # tighter than the fallback above, and evidence rather than
            # capability: it names the keys that actually reproduced.
            agrees = cross_check_measurement(block, dataset_path).get("agrees")
            stamped = block.get(VERIFIED_KEYS_FIELD)
            verified = (
                (list(stamped) if isinstance(stamped, (list, tuple, set)) else [])
                if agrees is True else []
            )
        except Exception as e:  # pragma: no cover - defensive
            logger.warning("Could not re-derive step %s: %s", step.get("id"), e)
    ledger.add_test(block, ref_id=step.get("id"), verified_keys=verified)


def _project_ledger(project_id: str, profile: dict[str, Any]):
    """Everything this project has actually MEASURED, as a gate ledger.

    Two sources, both recorded by the harness itself:
      * the dataset profile — what the profiler COUNTED: rows, columns, and per
        column its null and distinct counts. NOT the cells. Dumping the whole
        profile JSON here (the previous shape) put every sample value and every
        per-column min/max/mean into the grounding text — roughly 150 arbitrary
        numbers — and `_is_derived_number` searches every PAIR of them under
        eight operations, so a fabricated single-digit figure matched some cell
        by arithmetic and certified itself. Five of the gate's six remaining
        false negatives traced to this one `json.dumps`. Arithmetic over raw
        cells is not a derivation of a finding, it is a search.
      * the stdout of persisted steps THAT CARRY A PROVENANCE — real output of
        real execution. A step whose tool merely moved bytes (read_file,
        write_file) records no provenance and cannot be cited.

    Nothing a model wrote is in here, and that is enforced by DENYING any step
    whose recorded provenance does not say what kind of evidence it is. A
    ledger containing model prose would make the gate circular: the claim would
    ground itself, which is exactly what happened while every step with stdout
    was admitted regardless of the tool that produced it.
    """
    from app.engines.antihallucination import (
        AntiHallucinationEngine as Gate,
        Evidence,
        EvidenceKind,
    )

    ledger = Gate.ledger_for_run(dataset_profile=profile or None)
    if profile:
        # The counts, spelled out, so an honest "Null count: 0" still grounds —
        # and nothing else. `add_profile` (inside `ledger_for_run`) already
        # carries the column names and the row count; this adds the per-column
        # figures the profiler MEASURED, and no cell value.
        counted = [
            f"{profile.get('fileName') or 'dataset'} "
            f"rowCount={profile.get('rowCount')} columnCount={profile.get('columnCount')}"
        ]
        for column in profile.get("columns") or []:
            if not isinstance(column, dict):
                continue
            counted.append(
                f"{column.get('name')} nullCount={column.get('nullCount')} "
                f"distinctCount={column.get('distinctCount')}"
            )
        ledger.add(Evidence(
            kind=EvidenceKind.DATASET_PROFILE,
            content=" ".join(counted),
            ref_id=str(profile.get("fileName") or "dataset"),
            meta={"rowCount": profile.get("rowCount")},
        ))
    # The raw file, for re-deriving a persisted block's statistics below.
    dataset_path = str((store.get_project(project_id) or {}).get("datasetPath") or "")
    # DENY BY DEFAULT, via `store.admissible_steps` — the ONE definition of that
    # rule. Admitting every step with stdout re-opened the circularity this
    # ledger exists to prevent: the agent can write_file("r = 0.94127") then
    # read_file it, and the read observation — a figure the model invented —
    # grounded the claim that cited it. This check used to be written out here,
    # and again in `_has_measured_evidence`, and NOT AT ALL in
    # `artifacts.from_steps`, which is the copy the user's chat reply reads.
    # Legacy steps with no `groundingKind` field are still denied and still
    # logged rather than dropped silently; that reasoning moved with the rule.
    for step in store.admissible_steps(store.project_steps(project_id)):
        if not step.get("stdout"):
            continue
        kind = step.get("groundingKind")
        try:
            evidence_kind = EvidenceKind(str(kind))
        except ValueError:
            # An unrecognised provenance is not a licence to assume the best.
            logger.warning("Step %s has unknown groundingKind %r; not cited.",
                           step.get("id"), kind)
            continue
        if evidence_kind is EvidenceKind.RESULT_BLOCK:
            # THE PASSENGER-KEY HOLE. `add()` narrows the stdout to the result
            # block and then admits the block WHOLE — every key in it, as
            # grounding text. The filter that exists for exactly this
            # (`add_test`'s `verified_keys`) was never reached from here, so a
            # block whose feature/target/r/p/n are honest laundered every other
            # key printed beside them, at confidence 1.0. In-run, the agent loop
            # and the orchestrator both call `add_test`; only the ledger rebuilt
            # from PERSISTED steps — the one the chat gate uses — did not.
            _add_result_block(ledger, step, dataset_path)
            continue
        try:
            ledger.add(Evidence(
                kind=evidence_kind,
                content=str(step["stdout"]),
                ref_id=step.get("id"),
            ))
        except ValueError:
            # An unrecognised provenance is not a licence to assume the best.
            logger.warning("Step %s has unknown groundingKind %r; not cited.",
                           step.get("id"), kind)
    return ledger

def _has_measured_evidence(project_id: str, profile: dict[str, Any]) -> bool:
    """Does this project hold anything a claim could be checked AGAINST?

    This replaces `GATED_RESPONSE_KINDS`, a hand-picked pair of turn labels. The
    old condition was unreachable in practice: `analyse` always set a plan or an
    offer, and both disabled the gate, so across thirty live turns the gate ran
    zero times — including on a turn that asserted a checkable fact about the
    workspace.

    Turn labels were never the right question. The right question is whether
    there is evidence to check against: with a profiled dataset or a step that
    recorded real provenance, a sentence about this project can be wrong in a
    way the ledger can see. With an empty ledger every number is "ungrounded"
    and the gate can only deface ordinary conversation, which is what taught
    everyone to ignore it.
    """
    if profile:
        return True
    return any(
        s.get("stdout")
        for s in store.admissible_steps(store.project_steps(project_id))
    )


def _gate_reply(project_id: str, reply: str, profile: dict[str, Any]) -> tuple[str, dict | None]:
    """Run the anti-hallucination gate over one user-facing reply.

    The gate used to run ONLY inside the agent loop, which no route called — so
    every word a user actually read reached them unchecked. Returns the text to
    show (unsupported spans marked when the gate blocks) and the verdict.

    A gate that throws returns None, and None is not a pass: the caller stores
    nothing and the UI shows no badge, rather than a green one earned by an
    exception.
    """
    if not (reply or "").strip():
        return reply, None
    try:
        from app.engines.antihallucination import AntiHallucinationEngine as Gate

        result = Gate.check(reply, _project_ledger(project_id, profile))
    except Exception as e:  # pragma: no cover - defensive
        logger.warning("Gate failed on chat reply for %s: %s", project_id, e)
        return reply, None
    # The PROSE IS NOT TOUCHED. The gate used to splice its verdicts into the
    # sentence the user reads — by character offset, so it cut inside words
    # ("it'[UNSUPPORTED: s ]`churn_q2.csv`...") and it flagged the user's own
    # standing instruction back at them. A verdict is a badge beside the reply,
    # never an edit to it, and `annotated()` now returns the text unchanged, so
    # branching on `safe` here would only be a no-op pretending to be a guard.
    return reply, result.to_dict()


class Part:
    """One piece of the answer to one turn.

    The reply used to be a single mutable string assembled by an if/elif
    cascade, and the last branch to run won. That is how a verified live turn —
    "give me the pipeline script and also go find me a public churn dataset
    online" — produced a correct refusal that the user never saw: the boundary
    wrote its message into `reply`, and the fetch branch, which carried no
    `boundary.allowed` guard, overwrote it four branches later.

    A refusal cannot be overwritten by something that runs after it, because
    nothing writes over anything: each branch APPENDS a part, a refusal declares
    which kinds of part it forbids, and the forbidden ones are never produced.
    The other halves of a multi-intent message survive, which is the second half
    of the same bug.
    """

    __slots__ = ("kind", "text", "suppresses")

    def __init__(self, kind: str, text: str, suppresses: frozenset[str] = frozenset()):
        self.kind = kind
        self.text = text
        self.suppresses = suppresses


def time_columns(profile: dict[str, Any]) -> list[str]:
    """Columns that could order this dataset in time.

    Delegates. This used to be a name regex plus a dtype sniff living here, and
    it answered a question the profiler is in a better position to answer — so
    the rule now has ONE implementation, in `context_engine.order_columns`,
    which also knows whether the values are actually ordered. Kept as a name
    because callers and tests import it.
    """
    from app.engines.context_engine import order_columns

    return [c.name for c in order_columns(profile)]


async def _progress(project_id: str, note: str) -> None:
    """Say what is happening before a long call, over the transport that exists.

    Every long operation was a silent wait: 42 seconds probing data sources, 34
    parsing a PDF, and a chat turn that can take 27 — with nothing on screen but
    a cursor. There is already exactly one streaming mechanism in this app
    (`workflows.emit`, which every engine emits through), so this uses it rather
    than growing a second one. It is a no-op when nobody is attached to the
    stream, which is why it can be called unconditionally.
    """
    try:
        from app.api.workflows import emit

        await emit(project_id, "chat_progress", {"chatProgress": note})
    except Exception:  # pragma: no cover - telemetry must never fail a turn
        logger.debug("Could not emit chat progress for %s.", project_id)


def _pipeline_pointer(project_id: str) -> str:
    """What this workspace already holds, named, for the refusal to point at.

    The refusal's closing argument ("it is saved here and you can re-run it")
    was abstract at the exact moment a real saved pipeline existed: it refused
    to hand over a thing it had already built and then described that thing as
    the consolation prize without naming it.

    The "say it once, then say it short" half moved to
    `boundaries.export_refusal`, which de-dups against what the agent has
    actually said rather than against the refusal's own opening 200 characters
    — that self-comparison made every refusal after the first collapse to eight
    words, including in answer to a legitimate question about method.
    """
    saved = store.list_pipelines(project_id)
    if not saved:
        return ""
    latest = saved[0]
    return (
        f"\n\nIt is already built, here: {len(saved)} saved pipeline(s) in this "
        f"workspace — latest `{latest.get('pipelineId')}`"
        f"{' (' + str(latest.get('name')) + ')' if latest.get('name') else ''}, "
        f"{latest.get('stepCount')} step(s). Point it at a new file and it runs "
        "the same steps without you explaining any of this again."
    )


#: Where a fetch error stops being a reason and starts being a stack trace.
#:
#: Playwright appends its own transcript to every navigation failure — a "Call
#: log:" block, the url again, `waiting until "domcontentloaded"` — and the
#: whole thing was pasted into the user's chat, closing bracket and all.
#: Measured on a real turn: 312 characters of browser internals under a
#: one-line question about semiconductor news.
_FAILURE_NOISE = re.compile(
    r"(?is)\s*(call log:.*|browser also failed:.*|page\.goto:.*)$"
)

#: Protocol-level errors nobody can act on, in the words a person would use.
#: The code is kept where it is a real distinction and dropped where it is not:
#: "the site refused the connection" is actionable, `net::ERR_HTTP2_PROTOCOL_ERROR`
#: is the same fact spelled for a browser engineer.
_FAILURE_PLAIN = (
    ("err_http2_protocol_error", "the site broke the connection"),
    ("err_connection_refused", "the site refused the connection"),
    ("err_name_not_resolved", "that address does not resolve"),
    ("err_cert", "the site's certificate was rejected"),
    ("timed out", "it timed out"),
)

#: Status codes, matched as WHOLE NUMBERS. A bare `"403" in text` also matches
#: the middle of a URL: `https://a.com/40312.csv` reported "the site refused us
#: (403)" about a link that had simply timed out. The word boundaries are what
#: make it a status code rather than three digits.
_FAILURE_STATUS = (
    (re.compile(r"\b404\b"), "the page is not there (404)"),
    (re.compile(r"\b403\b"), "the site refused us (403)"),
    (re.compile(r"\b410\b"), "the page is gone (410)"),
    (re.compile(r"\b5\d\d\b"), "the site had an error"),
)


def _why_it_failed(error: str) -> str:
    """One short reason a person can act on, never the browser's transcript.

    THE ORDER IS THE WHOLE THING, and getting it wrong is how the first version
    of this broke. It stripped the noise FIRST and then looked for a known
    signal — but `net::ERR_CONNECTION_REFUSED` lives INSIDE the `Page.goto:`
    block that the strip removes, so every one of the `err_*` mappings was
    unreachable and the result was the dangling prefix "The browser could not
    open that page:". An error that began with `Page.goto:` was stripped to
    nothing and reported as "no reason given".

    So the text is READ before it is trimmed: the signal is looked for in
    everything the failure said, and the trim only decides what to show when
    nothing recognisable was found.

    The raw string is still on the record — `SourceCandidate.error` is
    unchanged and the sources panel holds it — so nothing is lost. What changes
    is that the CHAT gets the reason and not the stack.
    """
    raw = str(error or "")
    lowered = raw.lower()
    for needle, plain in _FAILURE_PLAIN:
        if needle in lowered:
            return plain
    for pattern, plain in _FAILURE_STATUS:
        if pattern.search(raw):
            return plain
    # Nothing recognised: show what it said, without the transcript.
    text = _FAILURE_NOISE.sub("", raw).strip()
    text = re.sub(r"\s+", " ", text).strip(" ;.,:()")
    if not text:
        return "no reason given"
    return text if len(text) <= 120 else text[:117].rstrip() + "…"


def _render_candidates(candidates: list[Any]) -> str:
    """The probed shortlist, as data.

    This was six canned English sentences and the largest block of hand-written
    prose in the route — the thing a user read every time they asked for data.
    The sentence around it is now written by the composer in their register; the
    list itself stays deterministic, because a list of real URLs with real sizes
    is data, not copy, and the model must not paraphrase a link.
    """
    from urllib.parse import urlsplit

    lines = []
    for c in candidates:
        pr = c.provenance
        size = f", ~{pr.sizeBytes / 1024:.0f} KB" if pr and pr.sizeBytes else ""
        if c.error:
            host = urlsplit(c.url).netloc or c.url
            title = str(c.title or "").strip()
            label = title if title and "://" not in title and len(title) <= 90 else host
            lines.append(f"- {label} ({host}) — {_why_it_failed(c.error)}")
        else:
            lines.append(
                f"- **{c.title}**{size} — {c.why or 'no description given'}  "
                f"<{pr.url if pr else c.url}>"
            )
    return "\n".join(lines)


def _artifacts_for(project_id: str) -> list[dict]:
    """Tables this project's measured output genuinely supports.

    Never raises into a turn: a reply is worth more than its illustrations, so
    a derivation failure costs the table and not the answer.
    """
    from app.engines import artifacts

    try:
        return artifacts.from_steps(store.project_steps(project_id))
    except Exception:
        logger.warning("could not derive artifacts for %s", project_id, exc_info=True)
        return []


def _refused_measurements(project_id: str) -> int:
    """Result blocks this workspace printed and the harness REFUSED to ground.

    THE DEFECT, MEASURED ON THE LIVE STORE (274 projects / 426 steps, read
    through a `mode=ro` URI). Spans between the result markers were parsed and
    required to `json.loads`, because the markers also appear in the harness's
    own instructional prose and counting a mention instead of a block
    overstated the first reading of this by 38%:

        runs holding at least one parseable result block        161
          runs whose blocks `from_steps` renders                148
          runs whose blocks it renders nothing from              13
        those 13 runs' block-carrying steps                      33
          provenance field ABSENT (persisted before it existed)   0
          provenance field PRESENT and empty -- i.e. REFUSED     33
        result blocks inside them                               173

    Every one of those 33 is the admissibility guard doing its job: the
    re-derivation could not reproduce the figure from the raw file, so it
    granted no provenance, and `from_steps` must go on rendering nothing from
    them -- a refused measurement arriving as a table stamped `measured` is
    the defect its own docstring records fixing once.

    What was missing is a SENTENCE. The user saw an empty panel on a workspace
    that had executed code, printed 173 figures and had every one of them
    correctly refused, and nothing anywhere said so. Persisted, cited, replayed
    -- and never EXPLAINED.

    ONLY THE REFUSED ONES. `is_admissible_step` tells a MISSING provenance
    field (history older than the field) apart from one present and empty (the
    guard refusing a figure), and so does this: a legacy step is a different
    fact and a count that pooled them would report the age of a project as a
    refusal. The live corpus holds 0 of the first and 33 of the second.

    ONE PREDICATE, NOT TWO. This also called `store.is_admissible_step` and a
    MUTATION TEST showed that call could be deleted with every test still
    green -- because "the field is present and empty" already implies
    inadmissible, and no step can be admissible with an empty field or
    inadmissible with a full one. A guard no test can fail is a guard that
    will be rewritten until it passes, so it is gone, and
    `test_the_refusal_count_agrees_with_the_admissibility_rule` asserts the
    agreement over all three step shapes instead of asserting it by calling it.

    Counts, never raises, and renders nothing: the figure itself stays
    unreadable, which is the whole point of having refused it.
    """
    # `artifacts._blocks_in` is the ONE spelling of "what is a result block" in
    # this codebase, and a second one here is how the two start to disagree --
    # the habit this file has paid for repeatedly. Imported by name, private or
    # not, exactly as `api/runs.py` reads `objective._DISTINCTIVE_CHARS`.
    from app.engines.artifacts import _blocks_in

    found = 0
    try:
        for step in store.project_steps(project_id):
            if not isinstance(step, dict):
                continue
            if "groundingKind" not in step or step.get("groundingKind"):
                continue
            found += len(_blocks_in(step.get("stdout")))
    except Exception:
        logger.warning("could not count refused measurements for %s",
                       project_id, exc_info=True)
        return 0
    return found


# THE CHART VOCABULARY HAS ONE OWNER, `engines/visualization`, and it is not
# this file. It was decided in four uncoordinated places, and the fourth —
# `artifacts._grouped_bar_chart` — drew an unsupported form as a bar chart in
# silence. The form regexes that used to sit here are now two TIERS there,
# because `where` beat `bar chart` and `distribution` beat `line graph`.
_YEARISH = re.compile(r"\b(?:year|yr|date|month|quarter|week|day|time)\b", re.I)
_NUMBER = re.compile(r"\b(?:18|19|20)\d{2}\b")
_CURRENT_TIME_WORDS = re.compile(r"\b(?:today|now|present|current(?:ly)?|latest)\b", re.I)
_OPEN_RANGE_WORDS = re.compile(r"\b(?:since|from|after)\b", re.I)
_GROWTH_WORDS = re.compile(r"\bgrowth|grow|increase|rise|change\b", re.I)
_COUNTRY_WORDS = re.compile(r"\bcountry\s*wise|country-wise|by\s+country|countries\b", re.I)
#: The two caps this file has always drawn with, named so the fit notes below
#: can cite the harness's OWN definition of a bar's shape and a grid's size
#: rather than inventing a threshold. Both values are unchanged.
_BAR_GROUP_CAP = 12
_HEATMAP_CELL_CAP = 144


def _requested_years(text: str) -> list[int]:
    """Years the user constrained, expanding open-ended ranges to this year."""
    years = [int(n) for n in _NUMBER.findall(text or "")]
    if years and (
        _CURRENT_TIME_WORDS.search(text or "")
        or (len(years) == 1 and _OPEN_RANGE_WORDS.search(text or ""))
    ):
        years.append(datetime.datetime.now(datetime.timezone.utc).year)
    return years
_LAT_NAMES = {"lat", "latitude", "y_lat", "ycoord", "y_coordinate"}
_LON_NAMES = {"lon", "lng", "long", "longitude", "x_lon", "xcoord", "x_coordinate"}


def _profile_column(profile: dict[str, Any], name: str) -> Optional[dict[str, Any]]:
    for col in profile.get("columns") or []:
        if isinstance(col, dict) and str(col.get("name") or "").lower() == name.lower():
            return col
    return None


def _column_names(profile: dict[str, Any]) -> list[str]:
    return [
        str(c.get("name") or "")
        for c in (profile.get("columns") or [])
        if isinstance(c, dict) and c.get("name")
    ]


def _mentioned_column(
    message: str,
    profile: dict[str, Any],
    *,
    numeric: Optional[bool] = None,
    prior: str = "",
    exclude: Iterable[str] = (),
) -> Optional[str]:
    """The column this turn named, falling back to an earlier turn's.

    THE ORDER IS THE WHOLE FIX and it used to be the dataset's. This returned
    the first PROFILE column found anywhere in the text, so a follow-up turn of
    "now headcount" after "bar chart of revenue by region" charted revenue and
    said so — grounded, rendered, and about the wrong column. `prior` is
    consulted only for a turn that named nothing, which is what keeps
    "now as a line graph" carrying the previous timeframe.
    """
    eligible = []
    for col in profile.get("columns") or []:
        if not isinstance(col, dict):
            continue
        name = str(col.get("name") or "")
        if not name:
            continue
        typ = str(col.get("type") or "")
        if numeric is True and typ != "numeric":
            continue
        if numeric is False and typ == "numeric":
            continue
        eligible.append(name)
    found, _how = visualization.resolve_mention(
        message, prior, eligible, exclude=exclude
    )
    return found


def _columns_by_type(profile: dict[str, Any], typ: str) -> list[str]:
    return [
        str(c.get("name") or "")
        for c in (profile.get("columns") or [])
        if isinstance(c, dict) and c.get("type") == typ and c.get("name")
    ]


def _geo_columns(profile: dict[str, Any]) -> tuple[Optional[str], Optional[str]]:
    lat = lon = None
    for name in _column_names(profile):
        norm = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
        parts = set(norm.split("_")) | {norm}
        if lat is None and parts & _LAT_NAMES:
            lat = name
        if lon is None and parts & _LON_NAMES:
            lon = name
    return lat, lon


#: The same cap `workspace_state._MAX_QUESTIONS` renders for the agent. Two
#: surfaces over one list must not disagree about how much of it exists.
_OPEN_QUESTION_CAP = 4


def _open_questions(project_id: str, run_state: Any) -> list[str]:
    """What this investigation asked and has never answered — ONE carrier.

    THIS ROUTE IS THE ONLY WRITER OF A QUESTION AND WAS NOT ITS READER. Every
    `inspect`/`analyse` intent of a chat turn is folded into the knowledge
    graph a few hundred lines below (`GraphRecorder.observe_question`), and
    `workspace_state._graph_lines` renders `knowledge_graph.unanswered()` into
    the block the agent loop compiles. So the agent has always been told. What
    stood here instead read `runs.state["research_program_state"]`, which over
    the live corpus is present on **0 of 291 runs** — its only writer is the
    workflow route in `engines/orchestrator.py`, which has produced none of
    them. The field was therefore `[]` on every turn ever served, while 59 of
    317 persisted graphs held a question nobody had answered.

    PRECEDENCE, STATED ONCE, AND NO SECOND CARRIER. `research_program_state`
    stays FIRST: it is the declared shape, the workflow route does write it,
    and deleting the branch would break that route the day someone runs it.
    The graph is the fallback because it is where the data actually is — the
    same object and the same `unanswered()` call the agent's block reads, not a
    copy of it into a new table.

    Never raises. An unreadable graph means "no open questions block", which is
    what this turn had before; it must never mean a failed chat turn.
    """
    program = (run_state.get("research_program_state") or {}) if isinstance(run_state, dict) else {}
    declared = [
        str(q.get("question") or "") for q in (program.get("unresolved_questions") or [])
        if isinstance(q, dict) and q.get("question")
    ]
    if declared:
        return declared[:_OPEN_QUESTION_CAP]
    try:
        from app.engines.graph_recorder import GraphRecorder

        unanswered = GraphRecorder(project_id).knowledge.unanswered()
    except Exception:  # pragma: no cover - a record must not fail the turn
        logger.warning("knowledge graph unreadable for open questions", exc_info=True)
        return []
    return [str(n.label) for n in unanswered if str(getattr(n, "label", "") or "").strip()][
        :_OPEN_QUESTION_CAP
    ]


def _prior_user_turns(transcript: list[dict[str, Any]]) -> str:
    """The last four user turns, WITHOUT this one.

    It used to return the four plus the current message as one blob, and every
    decision downstream read the blob — so the turn the user had just typed was
    indistinguishable from the four before it, and precedence could not be
    expressed at all. The blob is still built where a CONSTRAINT is being
    looked for (a timeframe survives a follow-up); it is the two halves being
    separable that makes "current explicit beats prior explicit" a rule rather
    than an aspiration.
    """
    prior = [
        str(m.get("content") or "")
        for m in transcript[-8:]
        if str(m.get("role") or "") == "user"
    ]
    return "\n".join(prior[-4:])


def _entity_axis(
    profile: dict[str, Any],
    message: str,
    df_columns: set[str],
    *,
    prior: str = "",
    exclude: Iterable[str] = (),
) -> Optional[str]:
    mentioned = _mentioned_column(
        message, profile, numeric=False, prior=prior, exclude=exclude
    )
    if mentioned and mentioned in df_columns:
        return mentioned
    names = _column_names(profile)
    if _COUNTRY_WORDS.search(message or ""):
        for preferred in ("Country", "Entity", "Location", "Name"):
            for name in names:
                if name.lower() == preferred.lower() and name in df_columns:
                    return name
    for name in names:
        col = _profile_column(profile, name) or {}
        if name in df_columns and str(col.get("type") or "") in {"categorical", "text"}:
            return name
    return None


def _choose_chart_axes(
    message: str,
    profile: dict[str, Any],
    *,
    prior: str = "",
    exclude: Iterable[str] = (),
) -> tuple[Optional[str], Optional[str]]:
    columns = [c for c in (profile.get("columns") or []) if isinstance(c, dict)]
    if not columns:
        return None, None
    x = _mentioned_column(
        message, profile, numeric=False, prior=prior, exclude=exclude
    )
    if not x:
        blocked = set(exclude)
        groupable = [
            str(col.get("name")) for col in columns
            if col.get("type") == "numeric"
            and 1 < int(col.get("distinctCount") or 0) <= _BAR_GROUP_CAP
            and str(col.get("name") or "") not in blocked
        ]
        x = visualization.first_mentioned(message, groupable)
    if not x:
        for col in columns:
            name = str(col.get("name") or "")
            if name and _YEARISH.search(name):
                x = name
                break
    if not x:
        for col in columns:
            name = str(col.get("name") or "")
            if name and col.get("type") in ("categorical", "datetime", "text"):
                x = name
                break
    if not x:
        x = str(columns[0].get("name") or "")

    y = _mentioned_column(
        message, profile, numeric=True, prior=prior, exclude=exclude
    )
    if y == x:
        y = None
    target = str(profile.get("targetCandidate") or "")
    if not y and target and target != x and (_profile_column(profile, target) or {}).get("type") == "numeric":
        y = target
    if not y:
        numeric_cols = [
            str(c.get("name") or "")
            for c in columns
            if c.get("type") == "numeric" and str(c.get("name") or "") != x
        ]
        y = numeric_cols[0] if numeric_cols else None
    return (x or None), (y or None)


def _chart_form(message: str, prior: str = "") -> str:
    """Delegated. The precedence and the two tiers live in the engine."""
    form, _how = visualization.resolve_form(message, prior)
    return form


def _direct_chart_step(
    project_id: str,
    message: str,
    row: dict[str, Any],
    *,
    prior_text: str = "",
    deliver: str = "chart",
) -> Optional[dict[str, Any]]:
    """Measure this turn against the dataset already in the workspace.

    `deliver="chart"` files a chart the user asked for. `deliver="measure"`
    runs the SAME measurement for a turn that asked for no picture and hands
    the numbers back to the caller WITHOUT filing anything — see
    `_measured_block`, and see §G3.2 of `ledgers/BUILD_DELIVERY.md` for the
    list of things that stays refused.

    This is a delivery rule, not a benchmark shortcut. A user who says
    "plot/show/visualise this" has asked for an artefact, not for a prose
    debate about whether a numeric year is a datetime. The chart still has to
    be measured from rows and travel through the normal artifact reader; this
    function only decides that the harness should do the obvious deterministic
    thing before the LLM can derail it.

    TWO TEXTS, NOT ONE BLOB. `prior_text` is the earlier turns and `message` is
    this one. Anything the user is CHOOSING — the form, the columns — resolves
    against this turn first and falls back to the earlier ones; anything they
    are CONSTRAINING — a year range, a growth framing — still reads
    `intent_text`, the two joined, because a constraint set two turns ago is
    meant to still hold. Those were the same string until this commit, which is
    why a follow-up of "now headcount" redrew the previous column.
    """
    profile = row.get("datasetProfile") or {}
    dataset_path = str(row.get("datasetPath") or "")
    if not profile or not dataset_path:
        return None

    path = Path(dataset_path)
    if not path.exists() or not path.is_file():
        return None

    intent_text = "\n".join(t for t in (prior_text, message) if t) or message
    names = _column_names(profile)
    levels = [
        str(v)
        for c in (profile.get("columns") or [])
        if isinstance(c, dict)
        for v in (c.get("levels") or [])
    ]
    # ONE KEYWORD USED TO ROUTE BOTH DIRECTIONS, and both were wrong.
    # Whether a PICTURE was asked for and whether the harness CAN measure
    # this turn are two different questions, and one regex over the
    # joined four-turn blob was the only answer to either. So "give me a
    # table of the average X for each Y" reached a model holding no rows,
    # which reported their absence as a fact about the workspace (6/6, two
    # domains, real model); and "how many rows does this dataset have?"
    # after any chart turn was answered with the chart (2/2, deterministic).
    if deliver == "chart":
        if not visualization.wants_a_picture(
            message,
            prior_text,
            # WHAT THE DATASET ITSELF HOLDS, not only its column names. The
            # second half of a charting conversation names a VALUE as often as
            # a column - "drop the <value> ones", "only the <value> rearings" -
            # and a rule that read column names alone took all of those with
            # it. Measured: 4 of BUILD_VIZ2's V3 regressions went red on the
            # narrower reading and green on this one.
            about_the_data=bool(
                visualization.mentions_in_order(message, names)
                or visualization.literals_in(message, levels)
            ),
        ):
            return None
    # MEASURE MODE ASKS FOR NOTHING AND SO INFERS NOTHING. The turn has to
    # NAME a number this dataset holds; a turn that names none of them gets
    # no groupby, which is what keeps "hi" free.
    # ponytail: the file is read per qualifying turn, as the chart path has
    # always done. Cache the frame on the project row if that is ever
    # measured to matter.
    elif not _mentioned_column(message, profile, numeric=True):
        return None
    # NOTHING DISTINGUISHED "CHOOSE THIS" FROM "ONLY WHERE THIS", so every
    # mention was a choice and getting precedence right is what made constraint
    # follow-ups wrong: "now only where X is above 0.8" drew a chart OF X,
    # unfiltered, with bars below the threshold the user had just set. A field
    # this turn compares to a LITERAL is dropped from this turn's choices; the
    # prior turn keeps its meaning, which is what redraws the previous chart
    # instead of inventing a new one.
    # A year inside a range this route APPLIES is not an abandoned literal.
    #
    # AND "APPLIES" IS SETTLED LATER THAN THIS LINE CAN SEE. This predicate asks
    # whether the DATASET holds a time column anywhere; the filter below runs
    # only when the CHOSEN x IS that column. So a question that restricted a
    # year and grouped by something else had its year dropped AND its
    # disclosure suppressed -- the figure measured over every row, offered as
    # the answer to a restricted question, in silence. That is the one shape a
    # ledger-consistency check certifies every time: every figure in the
    # sentence was genuinely measured, over rows nobody asked about.
    # `applied_restriction` below records what a branch ACTUALLY consumed, and
    # anything suppressed here and not consumed there is put back.
    consumable = (
        _NUMBER.findall(message or "")
        if any(_YEARISH.search(c) for c in names)
        else []
    )
    #: Set by whichever branch narrows the rows to the years the turn named.
    #: Written once per branch, read once, at the disclosure.
    applied_restriction = False
    literals = visualization.literals_in(message, levels, ignore=consumable)
    constrained = visualization.constrained_mentions(message, names, literals)
    x_col, y_col = _choose_chart_axes(
        message, profile, prior=prior_text, exclude=constrained
    )
    if not x_col or not y_col:
        return None
    # A FORM IS A PICTURE'S PROPERTY. In measure mode nobody asked for a
    # picture, so no form branch is legitimate and the default aggregate is the
    # only honest reading of the turn.
    chart_form = (
        _chart_form(message, prior_text)
        if deliver == "chart"
        else visualization.DEFAULT_FORM
    )

    try:
        import pandas as pd

        if path.suffix.lower() == ".parquet":
            df = pd.read_parquet(path)
        else:
            df = pd.read_csv(path)
    except Exception:
        logger.warning("could not read dataset for direct chart %s", dataset_path, exc_info=True)
        return None
    if x_col not in df.columns or y_col not in df.columns or df.empty:
        return None

    # If the user names a categorical value that exists in the data ("world
    # population" with Entity=World), filter to it. This is general entity
    # resolution over the attached table, not a special case for population.
    applied: set[str] = set()
    applied_where: list[tuple[str, str]] = []
    lowered = f" {message.lower()} "
    for col in _column_names(profile):
        if col in (x_col, y_col) or col not in df.columns:
            continue
        series = df[col]
        if series.dtype.kind not in "OUSb":
            continue
        values = [v for v in series.dropna().astype(str).unique().tolist() if v]
        for value in values[:500]:
            terms = {value.lower(), value.replace("_", " ").lower()}
            terms = {term for term in terms if len(term) >= 3}
            if any(f" {term} " in lowered for term in terms if term):
                df = df[series.astype(str) == value]
                applied.add(value)
                applied_where.append((col, value))
                break
        else:
            continue
        break

    blocks = []
    fit_notes: list[str] = []
    # THE FORM THE USER NAMED AND NOBODY HERE CAN DRAW, SAID OUT LOUD. It was
    # erased one layer above the branch built to disclose it: `resolve_form`
    # turned `pie` into `('grouped-bar', 'inferred_default')`, which is
    # byte-identical to what a turn naming no form returns, so `render_form`'s
    # downgrade branch was unreachable by construction and `formRequested`
    # appears in zero frontend files. The picture is still DRAWN — a refusal is
    # worse than a bar chart with a note (BUILD_VIZ2 V4) — and the sentence
    # that reports it now reports the loss too.
    if deliver == "chart":
        lost_form = visualization.unsupported_form(message)
        if lost_form:
            fit_notes.append(
                f"You asked for a {lost_form} and I have no renderer for that "
                f"form, so this is a {visualization.form_label(chart_form)} of "
                f"the same measurement."
            )
    if _GROWTH_WORDS.search(intent_text or ""):
        time_col = next(
            (c for c in _column_names(profile) if c in df.columns and _YEARISH.search(c)),
            None,
        )
        entity_col = _entity_axis(
            profile, message, set(df.columns), prior=prior_text, exclude=constrained
        )
        value_col = y_col if y_col in df.columns else str(profile.get("targetCandidate") or "")
        if not time_col or not entity_col or value_col not in df.columns:
            return None
        year_num = pd.to_numeric(df[time_col], errors="coerce")
        value_num = pd.to_numeric(df[value_col], errors="coerce")
        working = df.assign(__year=year_num, __value=value_num).dropna(
            subset=[entity_col, "__year", "__value"]
        )
        years = _requested_years(intent_text)
        if years:
            lo, hi = min(years), max(years)
            working = working[working["__year"].between(lo, hi, inclusive="both")]
            applied_restriction = True
        if working.empty:
            return None
        rows = []
        for entity, group in working.groupby(entity_col, dropna=True):
            ordered = group.sort_values("__year")
            if len(ordered) < 2:
                continue
            first = float(ordered.iloc[0]["__value"])
            last = float(ordered.iloc[-1]["__value"])
            if first == 0:
                continue
            growth = ((last - first) / abs(first)) * 100.0
            rows.append((str(entity), growth, int(ordered.iloc[0]["__year"]), int(ordered.iloc[-1]["__year"])))
        rows = sorted(rows, key=lambda r: abs(r[1]), reverse=True)[:12]
        if not rows:
            return None
        for entity, growth, start_year, end_year in rows:
            blocks.append({
                "measure": "growth_pct",
                "of": value_col,
                "by": entity_col,
                "group": entity,
                "value": growth,
                "unit": "%",
                "n": end_year - start_year + 1,
                "x_label": entity_col,
                "chart_form": "grouped-bar",
            })
        x_col, y_col, chart_form = entity_col, f"{value_col} growth", "grouped-bar"
    elif chart_form == "geo-map":
        lat_col, lon_col = _geo_columns(profile)
        if not lat_col or not lon_col or lat_col not in df.columns or lon_col not in df.columns:
            return None
        label_col = next(
            (c for c in _column_names(profile)
             if c not in {lat_col, lon_col, y_col} and c in df.columns
             and str(df[c].dtype) in ("object", "string", "category")),
            "",
        )
        working = df.assign(
            __lat=pd.to_numeric(df[lat_col], errors="coerce"),
            __lon=pd.to_numeric(df[lon_col], errors="coerce"),
            __value=pd.to_numeric(df[y_col], errors="coerce") if y_col in df.columns else None,
        ).dropna(subset=["__lat", "__lon"])
        if working.empty:
            return None
        for _, rec in working.head(200).iterrows():
            block = {
                "chart_form": "geo-map",
                "latitude": float(rec["__lat"]),
                "longitude": float(rec["__lon"]),
                "label": str(rec[label_col]) if label_col else "",
                "of": y_col,
            }
            if y_col in df.columns and pd.notna(rec.get("__value")):
                block["value"] = float(rec["__value"])
            blocks.append(block)
    elif chart_form in {"scatter", "bubble"}:
        numeric_cols = _columns_by_type(profile, "numeric")
        # IN THE USER'S ORDER, not the dataset's. This filtered `numeric_cols`,
        # so "plot mpg against weight" and "plot weight against mpg" produced
        # the same axes — the third copy of the ordering defect, and the one
        # where it shows up as a transposed picture rather than a wrong column.
        axes = visualization.axes_in_order(
            message,
            prior_text,
            [c for c in numeric_cols if c in df.columns],
            count=3 if chart_form == "bubble" else 2,
            exclude=constrained,
        )
        if len(axes) < 2:
            return None
        x_col, y_col = axes[0], axes[1]
        size_col = axes[2] if chart_form == "bubble" and len(axes) >= 3 else ""
        label_col = next(
            (c for c in _column_names(profile)
             if c not in {x_col, y_col} and c in df.columns
             and str(df[c].dtype) in ("object", "string", "category")),
            "",
        )
        assign = {
            "__x": pd.to_numeric(df[x_col], errors="coerce"),
            "__y": pd.to_numeric(df[y_col], errors="coerce"),
        }
        if size_col and size_col in df.columns:
            assign["__size"] = pd.to_numeric(df[size_col], errors="coerce")
        working = df.assign(**assign).dropna(subset=["__x", "__y"])
        if working.empty:
            return None
        # A FORM NOTHING IN THE DATA SUPPORTS STILL DRAWS, and is still filed
        # as grounded evidence. A scatter promises a relation between two
        # continuous quantities; over an x with a handful of values it draws
        # vertical stripes and says nothing. The form is NOT refused — a user
        # who asked for a scatter and gets a refusal is worse off — but the
        # count is stated, against this file's own idea of a bar's shape.
        # BOTH axes, because the user's phrasing decides which one the thin
        # column lands on and the picture is stripes either way.
        points = int(min(len(working), 200))
        if chart_form == "bubble" and not size_col:
            fit_notes.append(
                "No third numeric field was named, so every bubble uses the same size."
            )
        for axis, name in (("__x", x_col), ("__y", y_col)):
            distinct = int(working[axis].nunique())
            # RELATIVE TO WHAT IS DRAWN, not an absolute floor. Six dots over
            # six values is a small dataset, not stripes; the picture only
            # misleads when many points pile onto a few values.
            if distinct <= _BAR_GROUP_CAP and distinct < points:
                fit_notes.append(
                    f"`{name}` takes {distinct} distinct values, so this "
                    f"scatter is stripes; a bar chart would show it as a "
                    f"comparison."
                )
        for _, rec in working.head(200).iterrows():
            block = {
                "chart_form": chart_form,
                "x": float(rec["__x"]),
                "y": float(rec["__y"]),
                "x_label": x_col,
                "y_label": y_col,
                "label": str(rec[label_col]) if label_col else "",
            }
            if size_col and pd.notna(rec.get("__size")):
                block["value"] = float(rec["__size"])
                block["of"] = size_col
            blocks.append(block)
    elif chart_form == "heatmap":
        categorical = [
            c for c in _column_names(profile)
            if c in df.columns and c != y_col and str((_profile_column(profile, c) or {}).get("type")) != "numeric"
        ]
        if len(categorical) < 2:
            numeric = [c for c in _columns_by_type(profile, "numeric") if c in df.columns and c != y_col]
            categorical += numeric[: 2 - len(categorical)]
        if len(categorical) < 2:
            return None
        # THE FOURTH COPY OF THE ORDERING RULE, and the one no Gate-2 domain
        # exercised. This was `categorical[0], categorical[1]` — DATASET order —
        # so "heat map of X by A and B" and "... by B and A" drew the identical
        # grid, over two columns the user had not named, on either axis.
        axes = visualization.axes_in_order(
            message, prior_text, categorical, exclude=constrained
        )
        if len(axes) < 2:
            return None
        x_col, series_col = axes[0], axes[1]
        y_num = pd.to_numeric(df[y_col], errors="coerce")
        working = df.assign(__value=y_num).dropna(subset=[x_col, series_col, "__value"])
        if working.empty:
            return None
        cells = (
            working.groupby([x_col, series_col], dropna=True)["__value"]
            .mean()
            .reset_index()
        )
        grouped = cells.head(_HEATMAP_CELL_CAP)
        if len(cells) > _HEATMAP_CELL_CAP:
            fit_notes.append(
                f"This grid has {len(cells)} cells and the chart shows the "
                f"first {_HEATMAP_CELL_CAP}."
            )
        for _, rec in grouped.iterrows():
            blocks.append({
                "chart_form": "heatmap",
                "measure": "mean",
                "of": y_col,
                "by": x_col,
                "group": str(rec[x_col]),
                "series_by": series_col,
                "series": str(rec[series_col]),
                "value": float(rec["__value"]),
                "unit": "",
                "x_label": x_col,
                "y_label": series_col,
            })
    elif chart_form == "histogram":
        hist_col = _mentioned_column(
            message, profile, numeric=True, prior=prior_text, exclude=constrained
        ) or y_col
        if hist_col not in df.columns:
            return None
        series = pd.to_numeric(df[hist_col], errors="coerce").dropna()
        if series.empty:
            return None
        bins = min(12, max(4, int(len(series) ** 0.5)))
        counts = pd.cut(series, bins=bins).value_counts(sort=False)
        for interval, count in counts.items():
            blocks.append({
                "chart_form": "grouped-bar",
                "measure": "count",
                "of": hist_col,
                "by": "bin",
                "group": f"{interval.left:.3g}–{interval.right:.3g}",
                "value": float(count),
                "unit": "",
                "x_label": hist_col,
            })
        x_col, y_col = hist_col, "count"
    else:
        x_num = None
        if _YEARISH.search(x_col):
            x_num = pd.to_numeric(df[x_col], errors="coerce")
            years = _requested_years(intent_text)
            if years:
                lo, hi = min(years), max(years)
                df = df[x_num.between(lo, hi, inclusive="both")]
                x_num = pd.to_numeric(df[x_col], errors="coerce")
                applied_restriction = True
        y_num = pd.to_numeric(df[y_col], errors="coerce")
        working = df.assign(__chart_x=df[x_col], __chart_y=y_num).dropna(subset=["__chart_x", "__chart_y"])
        if working.empty:
            return None

        # One y per x is an identity chart. Repeated x values are aggregated because
        # a bar cannot stand over multiple values. Mean is the safest default for an
        # already-filtered entity; count/sum need the user to ask for them.
        grouped = (
            working.groupby("__chart_x", dropna=True)["__chart_y"]
            .mean()
            .reset_index()
            .rename(columns={"__chart_x": x_col, "__chart_y": y_col})
        )
        if x_num is not None:
            grouped["__order"] = pd.to_numeric(grouped[x_col], errors="coerce")
            grouped = grouped.sort_values(["__order", x_col])
        else:
            # THE SAME BRANCH THAT SORTS ALPHABETICALLY IS THE ONE THAT KNOWS.
            # A line asserts an order between neighbours; over a nominal column
            # the only order available is the alphabet, so the slope is an
            # artefact of the labels. Drawn as asked, and said.
            grouped = grouped.sort_values(x_col)
            if chart_form == "line":
                fit_notes.append(
                    f"`{x_col}` has no natural order, so the slope between "
                    f"points follows the labels alphabetically."
                )
        grouped = grouped.head(12)
        if grouped.empty:
            return None

        for _, rec in grouped.iterrows():
            group_value = rec[x_col]
            group_label = (
                str(int(group_value))
                if isinstance(group_value, (int, float)) and float(group_value).is_integer()
                else str(group_value)
            )
            blocks.append({
                "measure": "mean",
                "of": y_col,
                "by": x_col,
                "group": group_label,
                "value": float(rec[y_col]),
                "unit": "",
                "n": int(len(working[working["__chart_x"].astype(str) == str(rec[x_col])])),
                "x_label": x_col,
                "chart_form": chart_form,
            })
    if not blocks:
        return None

    # THE FILTER TRAVELS WITH THE MEASUREMENT, not only in the reply's notes.
    # `within_by`/`within` is the block contract's own name for "one filter
    # over the whole figure" (`artifacts._grouped_bar_chart`,
    # `verification_engine.cross_check_grouped_aggregate`), and this route
    # applied one and wrote neither -- so a mean over SOME rows was filed as a
    # group mean with nothing recording which rows, and `artifacts.from_steps`
    # could not tell it apart from the unfiltered measurement of the same
    # columns. Measured: after "bar chart of X by Y" then "only the <value>
    # ones", the project scope drew three bars of which one was filtered and
    # two were the older reading. The loop above applies AT MOST ONE pair --
    # it breaks on the first -- which is exactly what "one figure has one
    # filter" means downstream.
    if applied_where:
        within_by, within_value = applied_where[0]
        for block in blocks:
            block["within_by"] = within_by
            block["within"] = within_value

    # WHAT THE CHART COULD NOT DO, SAID OUT LOUD. A literal the user typed and
    # this path never used was dropped in silence while the reply said "Done" —
    # four realistic constraint follow-ups in a row redrew the previous picture
    # byte for byte and reported success. Include and exclude are the same
    # literal in the same position ("only the walnut ones" / "drop the walnut
    # ones"), so nothing deterministic applies them; naming them is the honest
    # floor and it is the whole of the relaxation.
    notes: list[str] = []
    seen: set[str] = set()
    # SUPPRESSED IS NOT CONSUMED. `consumable` took the turn's years out of
    # `literals` before the axes were chosen; if no branch then narrowed the
    # rows, they are exactly as undone as any other literal and belong in this
    # list. Measured on two invented domains before this line existed: "average
    # <metric> for each <group> in 2024" over a file holding a `year` column
    # returned the means over EVERY row with `notes == []`, while the same
    # question grouped BY the time column filtered correctly and said nothing,
    # which is right. One predicate, two cases, and only one of them was true.
    declared = [lit for lit, _at in literals]
    if not applied_restriction:
        declared += list(consumable)
    unapplied = [
        lit for lit in declared
        if lit not in applied and not (lit in seen or seen.add(lit))
    ]
    if unapplied:
        joined = ", ".join(f"`{lit}`" for lit in unapplied)
        notes.append(
            f"I did not apply {joined} — this chart is measured over every row "
            f"the dataset holds."
        )
    # A FILTER THAT DID RUN IS DISCLOSED TOO, and for the same reason. This
    # path matches a value anywhere in the turn and keeps those rows, which is
    # right for "the walnut ones" and is the OPPOSITE of "drop the walnut
    # ones" — one include-only rule serving two readings nothing here can tell
    # apart. Saying which rows were kept is what lets the user see it; guessing
    # the polarity is what this refuses to do.
    for col, value in applied_where:
        notes.append(f"Measured over the rows where `{col}` is `{value}`.")
    notes.extend(fit_notes)
    # NOTHING IS FILED FOR A TURN THAT ASKED FOR NOTHING. No run, no step, no
    # `groundingKind`, no `chart_form` block entering `artifacts.from_steps` —
    # which picks ONE chart per project by a fixed precedence over every step
    # the project ever filed, so a measurement filed here would change the
    # picture on screen for a turn that asked for no picture. It would also
    # move `stepCount`, which the client's "save this as a pipeline" button
    # reads. The measurement goes to the writer and to nowhere else.
    if deliver != "chart":
        return {"x": x_col, "y": y_col, "blocks": blocks, "notes": notes}

    from app.engines.investigation import RESULT_END, RESULT_START

    stdout = "\n".join(RESULT_START + json.dumps(b, default=str) + RESULT_END for b in blocks)
    run_id = f"chat-chart-{uuid.uuid4().hex[:10]}"
    step_id = f"{run_id}-chart"
    # THE CHART SAYS WHICH BYTES IT WAS MEASURED FROM. `record_request` opens
    # the same `runs` row this line always opened -- it calls
    # `store.create_run` itself, first thing -- and additionally files a
    # `request` node and a `dataset` node carrying the file's sha256, plus the
    # `used_by` edge between them. Measured before this line existed: 148 of
    # 291 runs in the store were `chat-chart-*` and every one of them held ZERO
    # graph nodes, so a recorded chart could not name the version of the file
    # it was drawn from, and `run_graph.attest` had nothing to check it
    # against. It is @_safe: it logs and returns, and cannot fail a turn.
    #
    # THE PATH IS RELATIVISED, AND THIS IS THE TRAP. `row["datasetPath"]` is
    # ABSOLUTE; every dataset node the loop path has ever written carries a
    # workspace-relative label (all 8 distinct labels in the corpus look like
    # `data/x.csv`). `_resolve` accepts an absolute path and would hash the
    # right bytes under the wrong label, and `attest`, `versions_of` and
    # `unchanged_since` all key on the label -- so the chat route's node would
    # be invisible to every one of them and to the loop's node for the same
    # file. Relative, or nothing.
    from app.engines import run_graph as _rg
    from app.engines import workspace_tools as _wt

    try:
        _root = _wt.project_root_if_exists(project_id)
        _rel = str(path.resolve().relative_to(_root.resolve())) if _root else ""
    except Exception:  # a path outside the project root, or no root yet
        _rel = ""
    _rg.record_request(run_id, project_id, message[:500],
                       dataset_path=_rel.replace("\\", "/"))
    step = {
        "id": step_id,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "type": "EXECUTION",
        "title": "chart_dataset",
        "description": " ".join(
            [f"Measured {y_col} by {x_col} for a requested chart."] + notes
        ),
        "stdout": stdout,
        "groundingKind": "result_block",
        "durationSec": 0.0,
        "agentAction": {
            "tool": "chart_dataset",
            "args": {"x": x_col, "y": y_col},
            store.AUTHORED_KEY: [],
        },
    }
    store.append_step(run_id, project_id, len(store.project_steps(project_id)), step)
    store.finish_run(run_id, "complete")

    # NO `artifacts` KEY. This used to carry `from_steps([step])` -- THIS
    # turn's step alone -- and the route returned it to the client while every
    # other return sent `_artifacts_for(project_id)`. Two scopes, one field,
    # nothing saying which. The route now sends the project's scope on every
    # turn (see the chat handler), the step above is already in it, and a
    # second derivation with no reader is a second answer waiting to disagree.
    out = {
        "x": x_col,
        "y": y_col,
        "form": chart_form,
        "bars": len(blocks),
        "step": step_id,
    }
    # ABSENT WHEN THERE IS NOTHING TO SAY, like `formRequested`: a run this
    # work does not concern files exactly the bytes it filed before.
    if notes:
        out["notes"] = notes
    return out


def _measured_block(measured: Optional[dict[str, Any]]) -> str:
    """The harness's own measurement, written for whoever writes the reply.

    THE DEFECT THIS EXISTS FOR IS A FALSE STATEMENT ABOUT THE WORKSPACE.
    Measured at the commit before this one, two fresh domains, three reps each,
    fresh project every time, real model:

        "give me a table of the average {m} for each {a}"
          0 artifacts, 8.0-27.5 s, and 6 of 6 denied holding the data —
          "I can't produce that table because I don't have the actual row
           values", "no analysis has been run in this workspace"
        "bar chart of the average {m} for each {a}"
          the real group means, from the rows, in 0.2 s, no model call

    Same file, same rows, same `groupby().mean()`. The only difference was
    which word the user typed, and the path that could not measure is the one
    that got to make a claim about whether the data existed.

    So the measurement is no longer gated on the user naming a picture. It is
    also NOT FILED — see `_direct_chart_step`. This is grounding: the rows
    reach the sentence that talks about them, and the writer decides the shape
    of the answer, which is what "table" asked for in the first place.
    """
    if not measured or not measured.get("blocks"):
        return ""
    blocks = measured["blocks"]
    first = blocks[0] if isinstance(blocks[0], dict) else {}
    measure = str(first.get("measure") or "mean")
    unit = str(first.get("unit") or "")
    lines = [
        "MEASURED FROM THE ATTACHED FILE BY THE HARNESS, for this turn. These "
        "are real values read from the rows just now, not an estimate and not "
        "something still to be computed:",
        f"  {measure} of `{measured['y']}` by `{measured['x']}`"
        + (f" ({unit})" if unit else "") + ":",
    ]
    for block in blocks:
        if not isinstance(block, dict) or "group" not in block:
            continue
        n = block.get("n")
        lines.append(
            f"    {block.get('group')} = {block.get('value')}"
            + (f"  (n={n})" if n is not None else "")
        )
    for note in measured.get("notes") or []:
        lines.append(f"  {note}")
    return "\n".join(lines)


@router.post("/{project_id}/chat")
async def chat(project_id: str, req: ChatDto):
    """Route one user turn through understanding, then answer all of it.

    Refused outright in execute mode. That refusal is HERE, at the route, and
    not in the composer: the one other guarantee of this shape in this product
    — the composer disabled during a run — is enforced by three lines of
    client state and nothing else, and the server accepts a mid-run chat POST
    quite happily. A promise kept only by a disabled button is a promise the
    next client breaks by accident.

    Every message used to be fed straight into the investigation machinery, which
    returns early with no dataset — so "hi" produced silence. Understanding now
    decides what was actually asked; the composer writes it; the boundaries
    decide what may not be done, before anything is planned.
    """
    row = store.get_project(project_id) or {}
    refusal = modes.refuse_if_execute(row.get("mode"), "Answering a message")
    if refusal:
        # 409, not 403: the workspace is in a state that forbids this and the
        # user can change it. 403 would say "never", which is wrong and sends
        # the interface somewhere else entirely.
        raise HTTPException(status_code=409, detail=refusal)

    from app.engines import boundaries, context_engine, delivery_tasks, ethics, memory, run_ledger
    from app.engines import workspace_tools as _wt
    from app.engines.acquire import discover
    from app.engines.boundaries import (
        check_export_request,
        strip_code_blocks,
        strip_export_steps,
    )
    from app.engines.context import (
        build as build_context,
        consumer_reserve_tokens,
        default_budget_tokens,
    )
    from app.engines.context_engine import (
        estimate_tokens, render_dataset, render_finding, render_ruled_out,
    )
    from app.engines import converse as converse_modes
    from app.engines.converse import reply as compose_reply
    from app.engines.style import measure as measure_style
    from app.engines.planner import plan as build_plan
    from app.engines.sources import list_sources, resolve_mentions
    from app.engines.understanding import understand

    message = (req.message or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="message is required")

    # BEFORE THE TURN IS PERSISTED. A mode nobody recognises is a caller bug,
    # and 200 would tell that caller its switch worked — the same call
    # `set_project_mode` makes thirty lines up, for the same reason. Raising
    # here rather than after `append_message` keeps a rejected turn out of the
    # transcript entirely.
    turn_mode = converse_modes.turn_mode(req.mode)
    if turn_mode and turn_mode not in converse_modes.TURN_MODES:
        raise HTTPException(status_code=400, detail=converse_modes.unknown_turn_mode(req.mode))

    row = store.get_project(project_id)
    if not row:
        # Previously this fell through to `or {}` and the store auto-created a
        # project row, so chatting to a stale id silently made a new workspace.
        raise HTTPException(status_code=404, detail="Project not found")
    profile = row.get("datasetProfile") or {}
    transcript = store.project_messages(project_id)
    pending_kind = "pending_deliverable"
    pending_delivery = store.latest_socratic(project_id, pending_kind) or {}

    # --- what this workspace durably knows -------------------------------
    # All four of these already existed and none of them reached the
    # conversation: the moat was built and unplugged.
    mem = memory.load(project_id)
    retracted = mem.retracted()
    # BOTH sets, on purpose, and this is the only caller that asks for them.
    # `project_findings` now drops retracted findings by default — every other
    # reader was serving a finding the user had explicitly disproved at its
    # original confidence — but this block SPLITS them into "ESTABLISHED" and
    # "FINDINGS THE USER HAS REFUTED", and the second half is the point.
    findings = store.project_findings(project_id, include_retracted=True)
    live_findings, refuted_findings = [], []
    for f in findings:
        # The whole finding, not its title. A title is "SUPPORTED: tickets ->
        # churn"; the reversal that makes the result worth reading lives in the
        # body, and passing the label alone is why chat answered a Simpson's
        # reversal with "your hunch is right on the money".
        (refuted_findings if f.get("id") in retracted else live_findings).append(
            render_finding(f)
        )

    ruled_out = render_ruled_out(store.project_hypotheses(project_id))
    run_state = (store.latest_run(project_id) or {}).get("state") or {}
    open_questions = _open_questions(project_id, run_state)

    # `render_dataset` already existed and this route had its own second
    # renderer of the same three facts. Two renderers, one used, guaranteed to
    # drift.
    dataset_summary = render_dataset(profile) or None
    screening = ethics.screen_columns(profile)

    persisted = [store.append_message(project_id, "user", message)]
    user_message_id = persisted[0]["id"]
    delivery_tasks.record_unread(project_id, user_message_id, message)

    # EVERYTHING THAT GOES IN THE PROMPT IS BUILT BEFORE THE BUDGET IS SET.
    #
    # These three blocks and the user's own message used to be appended AFTER
    # `build_context` had already spent the window, so they were charged to no
    # budget at all. The assembler's slack — `input_ceiling * (1 - 0.85)` — is
    # sized for "a style measurement and a screening line", and a real workspace
    # walks straight past it: 31,807 tokens assembled against a 30,000 ceiling,
    # `understand()` refused, and every gate downstream defaulting open on a
    # turn nothing had read. It is not a poison payload, it is a workspace with
    # a research program in it.
    #
    # So: build them, measure them, and hand the cost to the assembler as part
    # of the reserve. The transcript is what gives way — which is the right
    # thing to lose, because it is the one block whose older half is already
    # summarised elsewhere.
    screening_block = screening.as_prompt_block()

    # The research PROGRAM: which claims have been tested, which held and then
    # stopped holding, which rivals died and why, what is still open. This is
    # the block that lets "why has the forecast confidence fallen since
    # January" be answered from the record instead of guessed at, and it is the
    # part of the product a coding agent cannot reconstruct after the fact.
    #
    # It budgets itself and states its own omissions, so it cannot repeat the
    # incident where an unbudgeted memory block consumed 41k tokens and made
    # "hi" come back as an error string. Truncation drops CLAIMS, never the
    # entries a status was derived from — a shortened journal that turned a
    # relationship which stopped working into one that never worked would be
    # worse than no journal.
    # Bound before the try: the composer reads it further down, and a ledger
    # fault must degrade to "no program block", never to a NameError in chat.
    program_block = ""
    try:
        from app.engines import program

        program_block = program.render_for_context(project_id) or ""
    except Exception:  # pragma: no cover - the program block is additive
        logger.warning("program ledger unavailable for this turn", exc_info=True)

    # `@name` references inserted by the /source picker. Resolved against files
    # that actually exist: an unresolved mention is REPORTED, never quietly
    # dropped, because an answer about a different file would otherwise read as
    # an answer about the one they named.
    mentions = resolve_mentions(message, list_sources(project_id, profile))
    source_block = mentions.as_prompt_block()
    workspace_block = (
        "WHAT THIS WORKSPACE HOLDS ON DISK, read off it just now:\n"
        + _wt.workspace_tree(project_id)
    )

    # Resources the `/` picker attached. Same rule as `@name` mentions: one that
    # does not resolve is REPORTED, never quietly dropped, because a reply about
    # a different model reads exactly like a reply about the one they named.
    from app.engines import resources as resource_index

    refs = resource_index.resolve_many(req.resources, project_id)
    refs_block = refs.as_prompt_block()

    # A CLARIFY ANSWER IS NOT A NEW TASK. If the previous agent message asked a
    # structured question and this turn answers it, every downstream reader
    # must see the original objective rejoined to the answer. This has to run
    # BEFORE deterministic delivery: a blocked "make a chart" followed by
    # "Year" should continue into the chart route, not stop at another prose
    # turn that merely records the choice.
    #
    # `transcript` was read before this turn's user row was appended, so
    # `transcript[-1]` is still the agent message that asked. That identity is
    # what prevents a stale question from capturing an unrelated later turn.
    from app.engines import clarify as _clarify

    _resumed = _clarify.resume(
        store.latest_socratic(project_id, _clarify.STORE_KIND),
        message,
        last_message_id=(transcript[-1]["id"] if transcript else None),
        answers_question_id=req.answersClarify,
    )
    effective_message = _resumed or message
    if _resumed:
        store.save_socratic(project_id, _clarify.STORE_KIND, {})
        await _progress(project_id, "picking up where that question left off")

    direct_chart = None if turn_mode == converse_modes.TURN_DISCUSS else _direct_chart_step(
        project_id,
        effective_message,
        row,
        prior_text=_prior_user_turns(transcript),
    )
    if direct_chart:
        from app.engines.understanding import Intent
        from dataclasses import replace

        pending_id = str(pending_delivery.get("requestMessageId") or "")
        pending_task = next((task for task in delivery_tasks.verify(project_id)["open"]
                             if task.get("requestMessageId") == pending_id
                             and task.get("proof") == "chart"), None)
        direct_context = delivery_tasks.open_brief(
            project_id, exclude_request_id=user_message_id,
        )
        reading = await asyncio.to_thread(
            understand, effective_message,
            has_dataset=bool(profile), dataset_summary=dataset_summary,
            context_blocks=[direct_context] if direct_context else None,
        )
        intents = list(reading.intents) if reading.readable else []
        chart_index = next((index for index, intent in enumerate(intents)
                            if intent.deliverable == "chart"
                            or visualization.wants_a_picture(intent.ask)), None)
        if chart_index is None:
            chart_index = len(intents)
            intents.append(Intent("inspect", effective_message, deliverable="chart"))
        if pending_task and not intents[chart_index].related_task_id:
            intents[chart_index] = replace(
                intents[chart_index], related_task_id=pending_task["id"],
            )
        related_ids = delivery_tasks.related_requests(project_id, user_message_id, intents)
        delivery_tasks.record_request(project_id, user_message_id, message, intents)
        if pending_delivery.get("task"):
            store.save_socratic(project_id, pending_kind, {})
        boundary = check_export_request(
            "none",
            message,
            saved_pipelines=len(store.list_pipelines(project_id)),
            readable=True,
        )
        ethics_decision = ethics.check_protected_use("none", screening)
        form_name = visualization.form_label(direct_chart.get("form") or "")
        reply = (
            f"Done — I measured `{direct_chart['y']}` by `{direct_chart['x']}` "
            f"from the attached dataset and rendered it as a {form_name}."
        )
        # The route USED to stop at "Done" even when the turn asked for
        # something it had quietly ignored. Anything the chart could not do is
        # part of the same sentence the success is in.
        for note in direct_chart.get("notes") or []:
            reply += f" {note}"
        other_asks = [intent.ask for index, intent in enumerate(intents)
                      if index != chart_index]
        if other_asks:
            reply += " I haven't completed the other requests yet: " + "; ".join(other_asks) + "."
        # THE REPLY RECORDS WHICH MEASUREMENT DREW THE PICTURE. `stepId` has
        # always been on this row and was always NULL here, so the transcript
        # — the copy that survives a reload — could not say which of a
        # workspace's steps a chart reply rendered. Nothing new is keyed: the
        # id is the step's own, already persisted, already in a run. It is the
        # stable id a visualisation artifact was asked to have, recorded where
        # the reply lives instead of invented on the artifact.
        agent_message = store.append_message(
            project_id, "agent", reply, step_id=direct_chart.get("step"), offered=[]
        )
        for request_id in {user_message_id} | related_ids:
            delivery_tasks.link_response(project_id, request_id, agent_message["id"])
        persisted.append(agent_message)
        return {
            "projectId": project_id,
            "understanding": {
                "restatement": reading.restatement if reading.readable else message,
                "userGoal": reading.user_goal if reading.readable else "Render a chart from the current dataset.",
                "intents": [{"kind": intent.kind, "ask": intent.ask} for intent in intents],
                "responseKind": "inspect",
                "reasoning": (
                    "The chart was measured from the attached data. "
                    "Other asks, if any, remain independent obligations."
                ),
                "needsDataset": True,
                "topics": ["chart"],
                "clarifyingQuestion": None,
                "clarifyQuestion": None,
                "clarifyRefused": None,
                "asksToCreate": "",
                "asksToFetchData": False,
                "asksToExportPipeline": False,
                "exportTarget": "none",
                "isSmallTalk": False,
                "needsTimeDimension": bool(_YEARISH.search(str(direct_chart["x"]))),
                "protectedAttributeUse": "none",
                "usesProtectedAttribute": False,
                "durableFacts": [],
                "confidence": 1.0,
                "method": "deterministic",
                "readable": True,
                "degradedNote": None,
                "needsAnalysis": False,
            },
            "context": {"blocks": [], "dropped": []},
            "sources": mentions.to_dict(),
            "resources": refs.as_dict(),
            "offered": [],
            "boundary": boundary.to_dict(),
            "ethics": ethics_decision.to_dict(),
            "screening": screening.to_dict(),
            "memory": mem.to_dict(),
            "style": {},
            # THE FOURTH MEANING OF `gate: null`, now named. Nothing here was
            # written by a model: the bars were read off the dataset and filed
            # as a step, so the answer IS a measurement and the gate has nothing
            # to judge. Before this the null was byte-identical to the null on a
            # turn no model ever read.
            "parts": [
                {"kind": "status", "text": reply},
                {"kind": converse_modes.CONCLUSION_MEASURED, "text": ""},
            ],
            "plan": None,
            "planId": None,
            "reply": reply,
            "gate": None,
            "messages": persisted,
            "shouldInvestigate": False,
            # ONE SCOPE, AND IT IS THE PROJECT'S. This route had two: here, the
            # blocks of THIS turn's step, and on every other return
            # `_artifacts_for(project_id)`, the blocks of every step the
            # project ever filed. Nothing in the response said which one the
            # client got, and the client ASSIGNS — so a bar chart turn replaced
            # the panel with this turn's chart and the next prose turn replaced
            # it again with the project's, which was a different picture. The
            # client's own comment already states the contract this now keeps:
            # "they are derived from the project's steps, so they describe what
            # the workspace has measured rather than what any single reply
            # said" (`lib/store.tsx`). Measured over the 46-turn replay: the
            # bars drawn are the same either way on all 46, because the step
            # this turn just filed IS the newest figure. The substitution was
            # the only difference, and it is gone rather than disclosed.
            "artifacts": _artifacts_for(project_id),
            "clarify": None,
            "clarifyRefused": None,
        }

    # THE SAME MEASUREMENT, FOR A TURN THAT ASKED FOR NO PICTURE. Everything
    # above this line is about delivering an artifact; this is about the rows
    # reaching the sentence that talks about them. A turn naming a number this
    # file holds gets that number measured and handed to the writer, whatever
    # noun the user used for the shape they want it in.
    _measured = None if turn_mode == converse_modes.TURN_DISCUSS else _direct_chart_step(
        project_id,
        effective_message,
        row,
        prior_text=_prior_user_turns(transcript),
        deliver="measure",
    )
    measured_block = _measured_block(_measured)
    #: WHAT THE HARNESS'S OWN MEASUREMENT DID NOT DO, kept for the reader and
    #: not only for the writer. `_measured_block` puts these notes in the
    #: PROMPT of the model that writes the answer, which is advice -- and this
    #: project has measured at least six times that telling a model what to say
    #: is not a mechanism. The chart path has always put its notes in the reply
    #: itself (see the early return above); the measure path, which is the one
    #: a plain question takes, told the writer and hoped.
    #:
    #: The note that matters most here is "I did not apply <restriction>": the
    #: figure is real, every digit of it would ground, and it is the mean over
    #: rows the question excluded. A reader who is not told that cannot tell it
    #: from the answer they asked for.
    measured_caveats = list((_measured or {}).get("notes") or [])
    delivery_block = delivery_tasks.open_brief(
        project_id, exclude_request_id=user_message_id,
    )

    # The appended blocks plus the turn itself, charged on top of the consumer's
    # fixed system prompt. `understand` adds `USER MESSAGE:\n` to the message and
    # this is a reserve, so it is measured with the same estimator and rounded
    # up rather than modelled exactly.
    appended = [
        b for b in (screening_block, program_block, source_block, workspace_block, refs_block,
                    measured_block, delivery_block, effective_message) if b
    ]
    appended_tokens = sum(estimate_tokens(b) for b in appended) + 64

    # The whole conversation, budgeted — not the last eight messages cut to 200
    # characters each. Durable blocks lead and are not charged to the budget, so
    # a standing preference cannot be the first thing eviction reaches.
    ctx = build_context(
        transcript,
        dataset_summary=dataset_summary,
        findings=live_findings,
        refuted_findings=refuted_findings,
        ruled_out=ruled_out or None,
        open_questions=open_questions,
        memory_block=memory.render_block(mem),
        plan_brief=(store.latest_plan(project_id) or {}).get("plan", {}).get("approach"),
        budget_tokens=default_budget_tokens(consumer_reserve_tokens() + appended_tokens),
    )
    context_blocks = ctx.as_blocks()
    if pending_delivery.get("task"):
        context_blocks.append(
            "UNFINISHED USER REQUEST (not a completed artifact): "
            + str(pending_delivery["task"])[:400]
            + ". If this turn supplies a source or missing detail, continue that "
            "request rather than treating the detail as a new objective."
        )
    for block in (screening_block, program_block, source_block, workspace_block,
                  measured_block, delivery_block):
        if block:
            context_blocks.append(block)

    # Include the turn being answered: it is not in `transcript` (read before
    # the append) and it is the strongest signal of how this person writes now.
    styled_transcript = transcript + [{"role": "user", "content": message}]
    style = measure_style(styled_transcript)

    # OFF THE EVENT LOOP. This is a blocking network call to the LLM, and it ran
    # directly on the loop: measured, `/health` went from 0.22s idle to 14.56s
    # with two chats in flight, and a turn from 11s to 90s, because every other
    # request — including the SSE stream that makes a running agent look alive —
    # waited behind whichever chat happened to be talking to the model.
    await _progress(project_id, "reading what you asked for")
    u = await asyncio.to_thread(
        understand,
        effective_message,
        has_dataset=bool(profile),
        dataset_summary=dataset_summary,
        context_blocks=context_blocks,
    )
    from dataclasses import replace

    continuing_delivery = bool(
        pending_delivery.get("task") and u.continues_previous_task
        and transcript and transcript[-1].get("role") == "agent"
        and delivery_tasks.response_belongs_to(
            project_id, str(pending_delivery.get("requestMessageId") or ""),
            str(transcript[-1].get("id") or ""),
        )
    )
    intents = list(u.intents)
    fallback_id = str(pending_delivery.get("requestMessageId") or "")
    fallback_task_id = ""
    if continuing_delivery and len(intents) == 1 and fallback_id:
        matching = next((task["id"] for task in delivery_tasks.verify(project_id)["open"]
                         if task.get("requestMessageId") == fallback_id), "")
        if matching and not intents[0].related_task_id:
            intents[0] = replace(intents[0], related_task_id=matching)
            fallback_task_id = matching
    related_ids = delivery_tasks.related_requests(
        project_id, user_message_id, intents, fallback_task_id=fallback_task_id,
    )
    new_tasks = delivery_tasks.record_request(
        project_id, user_message_id, message, intents,
        social=(u.method == "small_talk"),
    )
    delivery_request_id = user_message_id if new_tasks else (
        next(iter(sorted(related_ids)), user_message_id)
    )

    # What they asserted, kept — before anything else can fail. This is the one
    # write that makes the product a second brain instead of a transcript.
    if u.durable_facts:
        mem = memory.record(
            project_id, u.durable_facts, source_message_id=user_message_id,
            stated_at=persisted[0].get("createdAt"),
        )

    # THE KNOWLEDGE GRAPH FOLLOWS THE CONVERSATION, not the run.
    #
    # Every turn is read for intent here whether or not a run follows, and
    # until now none of that reached the graph: a project the user had talked
    # to for twenty turns without starting a run had an empty
    # `knowledge_graph.labrynn`. The graph is meant to be what the
    # investigation is made of, and a conversation IS the investigation before
    # any tool has run.
    #
    # Guarded and quiet: a record of the turn must never be able to fail the
    # turn. Same trade `_record_workspace_state` makes.
    try:
        from app.engines.graph_recorder import GraphRecorder

        _graphs = GraphRecorder(project_id)
        _basis = f"message:{user_message_id}"
        _intent = _graphs.observe_intent(u, basis=_basis)
        # AND THE QUESTIONS IT ASKED. `intent` and `goal` are produced for every
        # turn including a greeting, so a graph built out of them alone holds
        # nothing but the fact that somebody spoke — which is why it is not
        # worth a file (`graph_recorder._worth_writing`). A question is the
        # first thing a conversation contributes that the investigation is
        # actually made of, and it is what makes the graph accumulate from
        # talking rather than only from running.
        #
        # `inspect` and `analyse` ONLY. Those are the kinds that ask something
        # OF THIS DATA. `converse` is small talk, `advise` is a methodology
        # question about the world rather than about this workspace, and
        # `clarify` is the harness saying it could not read the turn — none of
        # the three is a question the investigation has to answer.
        for _ask in u.intents:
            if getattr(_ask, "kind", "") in ("inspect", "analyse"):
                _graphs.observe_question(
                    getattr(_ask, "ask", ""), basis=_basis, raised_by=_intent or "",
                )
        _graphs.persist()
    except Exception:
        # WARNING, NOT DEBUG. A record of the turn must never fail the turn —
        # that trade stands — but at `debug` this swallowed its own reason on a
        # service that logs at INFO, so "the graph stopped updating" was a
        # silent failure with the traceback already computed and thrown away.
        logger.warning("knowledge graph not updated for this turn", exc_info=True)

    # --- boundaries, decided before anything is planned or fetched -------
    boundary = check_export_request(
        u.asks_to_export_pipeline,
        message,
        # What this workspace actually holds, so the refusal names it instead of
        # describing the consolation prize in the abstract.
        saved_pipelines=len(store.list_pipelines(project_id)),
        # An unread turn is not a permitted turn. Every permissive default —
        # `asks_to_export_pipeline=False` included — is exactly what a failed
        # understanding call produces, so the boundary has to know the reading
        # failed rather than infer consent from its own defaults.
        readable=u.readable,
    )
    # FAIL CLOSED, on protected data only. `protected_attribute_use` defaults to
    # "none" and the degraded path never sets it, so an unreachable model read
    # as a permit on exactly the turns that most need reading.
    #
    # The test is `not certified_clean`, not `any_sensitive`: `any_sensitive` is
    # False both for "the screen looked and found nothing sensitive" and for
    # "the screen recognised none of these column names", which are opposite
    # states. A file whose sex and race columns are called `col_7` and `group_a`
    # read as clean, so allocative work on it was allowed on exactly the
    # degraded turns the gate exists for. It does not brick ordinary work: on a
    # degraded model `build_plan` cannot run anyway.
    ethics_decision = (
        ethics.unreadable_request(screening, u.degraded_note)
        # `screening.profiled` first: with no dataset attached there is nothing
        # to fail closed ABOUT, and `certified_clean` is False for an unscreened
        # workspace too — so without this an empty workspace with an unreachable
        # model was told "this dataset has 0 column(s) I couldn't classify".
        if (u.method == "unavailable" and screening.profiled
            and not screening.certified_clean)
        else ethics.check_protected_use(u.protected_attribute_use, screening)
    )

    # Is this turn about the WORK at all? Not the same question as "which
    # machinery does it need", and the route used to answer it with the intent
    # kinds, which are contaminated. Measured, same words, one variable:
    #
    #   empty workspace   "tell me something interesting" -> converse
    #   churn.csv loaded  "tell me something interesting" -> analyse
    #
    # A dataset in front of the classifier makes every ambiguous turn a data
    # question, so a gate that reads the classifier's label inherits the pull it
    # exists to stop. `is_small_talk` is reported about the MESSAGE and enforced
    # here — the same model-detects/harness-enforces split as the boundary above.
    small_talk = u.is_small_talk and not u.asks_to_fetch_data

    # What this agent has actually said in this workspace. Both refusals de-dup
    # against it, and so does the composer — one list, so "have I said this
    # already" has one answer.
    prior_agent_replies = [
        str(m.get("content") or "") for m in transcript
        if str(m.get("role") or "") == "agent"
    ]

    parts: list[Part] = []
    if not boundary.allowed:
        # A refusal suppresses every channel that could DELIVER the refused
        # thing, and composed prose is one.
        #
        # It used to suppress "plan" only, so a second intent in the turn — the
        # word "hi," is enough — ran the composer beside the refusal, and the
        # composer wrote the pipeline out as a numbered English procedure:
        # libraries, `train_test_split(..., random_state=42, stratify=y)`,
        # hyperparameters, six steps. Reproduced twice on a fresh workspace, on
        # the first turn. Both last-mile guards miss it by construction —
        # `strip_code_blocks` needs fences and there are none, `redact_source`
        # needs a string that parses and an English list does not — so the only
        # place it can be stopped is here, by not producing it.
        #
        # The other non-prose halves still run: `sources` is not suppressed, so
        # "give me the script and find me a churn dataset" still gets its
        # shortlist. What is lost is a paragraph beside a refusal, which is the
        # thing the refusal already says.
        parts.append(Part(
            "refusal",
            boundaries.export_refusal(
                boundary.message or "", prior_agent_replies, _pipeline_pointer(project_id)
            ),
            frozenset({"plan", "prose"}),
        ))
    if not ethics_decision.allowed:
        # Allocative use is refused, and so is the work that would feed it —
        # including a paragraph explaining how to do it anyway.
        parts.append(Part(
            "refusal",
            ethics.refusal_for_turn(ethics_decision.message or "", prior_agent_replies),
            frozenset({"plan", "sources", "prose"}),
        ))

    suppressed: set[str] = set()
    for p in parts:
        suppressed |= p.suppresses
    # DISCUSS IS A PROMOTION, NOT A NEW BRANCH. The guard below is already
    # `"plan" not in suppressed`; the set it reads was reachable only from the
    # route's own refusal parts, so the capability existed and no caller could
    # get at it — this codebase's most common defect, and the reason this is
    # one line rather than a second state machine.
    #
    # It suppresses affordances, never prose: the reply, the refusals, the
    # clarify buttons, the degraded note and the gate all still run. What the
    # user does not get is a card asking them to run something and a shortlist
    # asking them to download something.
    if turn_mode == converse_modes.TURN_DISCUSS:
        suppressed |= converse_modes.DISCUSS_SUPPRESSES

    the_plan = None
    offered: list[dict[str, Any]] | None = None
    brief: list[str] = []
    if continuing_delivery:
        brief.append(
            "The user's unfinished request is: "
            + str(pending_delivery["task"])[:400]
            + ". This turn supplies a detail for that request. Do not call a "
            "source search or recommendation the requested deliverable."
        )
    refusals = [p for p in parts if p.kind == "refusal"]
    if refusals:
        brief.append(
            "you have ALREADY refused part of this, and the refusal is shown to them "
            "in full above your reply — do not repeat it, restate the policy, or "
            "offer a way around it"
        )
    if ethics_decision.question:
        brief.append(f"ask them this before doing the work: {ethics_decision.question}")
    if turn_mode == converse_modes.TURN_DISCUSS:
        # A FACT ABOUT WHAT THE HARNESS DID, in the same channel every other
        # fact reaches the composer through. Not a line added to
        # `converse.SYSTEM`: this is volatile per-turn context, so it costs the
        # preamble ceiling nothing.
        brief.append(converse_modes.DISCUSS_BRIEF)

    # A question that needs a time axis, asked of data that has none, cannot be
    # answered by any plan — so no plan is offered and the composer is told why.
    # Staging a forecast card on cross-sectional data promises a run that would
    # fail, which is worse than saying the data cannot answer it.
    # The brief is DERIVED from the profile now. The hand-written sentence it
    # replaces asserted "every column is a single snapshot per row" — a fact the
    # harness had never checked, and one that is simply wrong about a file of
    # twelve ordered months.
    unanswerable = None
    if u.needs_time_dimension and profile and not context_engine.order_columns(profile):
        unanswerable = context_engine.no_time_dimension_brief(profile)
        brief.append(unanswerable)

    if ("plan" not in suppressed and u.needs_analysis and profile
            and not small_talk and not unanswerable):
        # Plan before spending compute, so the user can see and redirect the
        # intent rather than discovering it from twelve executed steps.
        await _progress(project_id, "drafting an analysis plan for your approval")
        p = await asyncio.to_thread(
            build_plan,
            u.restatement,
            dataset_summary=dataset_summary,
            target=profile.get("targetCandidate"),
            user_goal=u.user_goal,
            prior_findings=live_findings,
            # Their standing facts, recorded in this workspace, reach the plan:
            # measured live, this is what turned "use monthly_spend" into
            # "screen_leakage - ensure monthly_spend is excluded" after the user
            # said that column was filled in after churn.
            project_id=project_id,
        )
        the_plan, _stripped = strip_export_steps(p.to_dict())
        # No canned sentence here any more. The plan renders as a card the user
        # confirms; the composer is told the facts and writes the line in their
        # register, which is what the hand-written one could never do.
        brief.append(
            f"you filed a plan of {len(the_plan.get('steps') or [])} step(s) for their "
            f"approval — it is on screen as a card, they have to say run it. "
            f"Approach: {(the_plan.get('approach') or '')[:300]}"
        )

    if "sources" not in suppressed and (u.asks_to_fetch_data or (u.needs_analysis and not profile)
                                        or (continuing_delivery and not profile)):
        # PROPOSE, do not download. Fetching whatever the model recalled and
        # attaching it silently takes a decision that is the user's: it is
        # their workspace, their disk, and their judgement about which
        # publisher to trust. Each candidate is PROBED (a couple of kilobytes,
        # enough to prove the link resolves) so the shortlist is real links
        # rather than a model's recollection — the body is only fetched once
        # they say so.
        # 42 seconds of silence, measured. Probing is the slowest thing this
        # route does and the least obviously in progress.
        await _progress(project_id, "searching public data sources for that")
        source_query = u.source_query.strip()
        if not source_query or len(source_query) > 180 or "?" in source_query:
            source_query = " ".join(
                part for part in (str(pending_delivery.get("task") or ""), message)
                if part
            )[:180] or message
        candidates = await asyncio.to_thread(discover, source_query)
        offered = [c.to_dict() for c in candidates]
        reachable = [c for c in candidates if not c.error]
        listing = _render_candidates(candidates)
        if listing:
            parts.append(Part("sources", listing))
        brief.append(
            f"you probed {len(candidates)} source(s) for them; {len(reachable)} responded "
            "and are listed under your reply. NOTHING is downloaded yet — they pick, or "
            "paste their own link. Do not repeat the list."
            if candidates else
            "you looked for sources and none of the ones you could reach responded"
        )

    # --- one composition, covering every prose ask in the turn -----------
    # `advise` and `inspect` replies used to be lifted out of the classifier's
    # JSON schema at temperature 0.2 and never saw the style measurement: the
    # same person, in the same conversation, got seven lowercase words on one
    # turn and 430 words of title-case headings with LaTeX on the next.
    prose_intents = u.prose_intents
    # The only thing they asked for is the thing that was refused. The refusal
    # is the whole answer; a composed paragraph beside it can only soften it or
    # contradict it. With a second intent in the turn, that other half still
    # gets answered — losing it is the bug this whole structure exists to fix.
    # ...and a refusal that suppresses prose suppresses it however many other
    # intents the message carries. Counting intents was the bypass: prepending
    # "hi," to an export request made `len(u.intents)` 2 and the composer ran.
    compose = (
        "prose" not in suppressed
        and not (refusals and len(u.intents) <= 1)
        and not (continuing_delivery and not profile and len(u.intents) == 1)
    )

    spoken = None
    if compose:
        asks = [i.ask or u.restatement for i in prose_intents]
        chat_ctx = ctx
        if small_talk:
            # Pure conversation gets the transcript and their own facts, and
            # NOT the column list: a model handed a schema finds the data angle
            # in "how was your weekend", because that is what is in front of it.
            chat_ctx = build_context(
                transcript, memory_block=memory.render_block(mem), scope="conversation",
            )
        composed_blocks = chat_ctx.as_blocks()
        if screening_block and chat_ctx is ctx:
            composed_blocks.append(screening_block)
        # Handed the facts rather than asked not to invent them. Without these
        # the composer told a user "all 5 planned statistical tests finished
        # cleanly" about an INTERRUPTED run, and said it had "locked in this
        # pipeline spec" for a workspace holding none.
        if not small_talk:
            composed_blocks.append(run_ledger.render_run_status(project_id))
            # The research PROGRAM, handed to the writer and not only to the
            # classifier. `context_blocks` above goes to `understand`; this list
            # is rebuilt from `chat_ctx`, so appending there alone meant the
            # turn was CLASSIFIED with the program in view and then ANSWERED
            # blind — "why has confidence fallen since January" reached the one
            # call that had the history and not the one that writes the reply.
            if program_block:
                composed_blocks.append(program_block)
            # BOTH CALLS, for the reason the `program_block` comment above
            # gives: a turn classified with the numbers in view and then
            # ANSWERED blind is the defect this block exists to end.
            if measured_block:
                composed_blocks.append(measured_block)
            if delivery_block:
                composed_blocks.append(delivery_block)
            composed_blocks.append(boundaries.pipeline_state_brief(project_id))
            # WHAT IS ON THE DISK, handed to the writer, beside the five blocks
            # already appended for exactly this reason. MEASURED: asked about
            # four files sitting in `data/`, this route replied "No files are
            # present in this workspace — none were uploaded." Nothing lied;
            # nothing LOOKED. `chat_ctx`, `run_ledger`, the program block, the
            # measured block and `pipeline_state_brief` are every one of them
            # store reads, so a file the project row does not name does not
            # exist to this route, and `workspace_tools.list_files` had no
            # caller on it at all.
            #
            # NOT A NEW FACT, A MISSING READER: the agent route has carried
            # this same text in its prompt every turn (`agent_loop.py:12232`).
            # Bounded at 60 entries with the cut named, and it returns
            # "(workspace is empty)" on an empty project — which is the one
            # case the old reply got right and this keeps right.
            composed_blocks.append(workspace_block)
        # EVERYTHING written by a call that saw the work context is work
        # context. Scoping only the context OBJECT left three doors open: the
        # restatement, the per-intent asks and the clarifying question are all
        # produced by `understand`, which is handed the dataset — so at
        # conversation scope they carry the pull straight back in
        # ("acknowledge and offer to continue with the churn data"). Conversation
        # scope now means the composer sees the transcript, their durable facts,
        # and their actual message. Nothing else.
        if not small_talk:
            if asks:
                composed_blocks.append(
                    "EVERY ASK IN THIS TURN — answer all of them in one reply:\n"
                    + "\n".join(f"  - ({i.kind}) {a}" for i, a in zip(prose_intents, asks))
                )
            if u.clarifying_question:
                composed_blocks.append(
                    f"THE THING YOU ARE MISSING, IF YOU NEED IT: {u.clarifying_question}"
                )
        await _progress(project_id, "writing the reply")
        spoken = await asyncio.to_thread(
            compose_reply,
            message,
            context_blocks=composed_blocks,
            restatement=(None if small_talk else u.restatement),
            style_block=style.as_prompt_block(),
            # Its own measured habits — this is what "do not end every message
            # with a question" was trying and failing to be.
            self_style_block=measure_style(transcript, include="agent").as_prompt_block(
                subject="YOU HAVE BEEN WRITING (your own replies here)"
            ),
            brief=brief,
            prior_replies=prior_agent_replies,
        )

    if spoken:
        # Generated code does not leave the harness, and a chat reply is a way
        # out. Verified live twice: under a correct export refusal the composer
        # wrote a full pandas/sklearn churn pipeline underneath it, and asked
        # "how many rows is this file" it answered with a script to count them
        # rather than the row count it had been handed. The prompt asks it not
        # to; a request is not a guard, so the harness makes it true.
        spoken, removed_blocks = strip_code_blocks(spoken)
        if removed_blocks:
            logger.warning(
                "Composed reply for %s carried %d code block(s); removed.",
                project_id, removed_blocks,
            )
        # And the unfenced spelling. `strip_code_blocks` only sees ``` fences;
        # the same reply written as a bare `import pandas as pd; df = ...` line
        # is the same pipeline leaving through the same door. This is the write
        # half of the value-shaped scrub the router applies on the way out.
        spoken = redact_source(spoken)

    gate = None
    # THE FACT `gate: null` WAS THROWING AWAY. Measured at `671defa`: a turn the
    # model never read and a turn whose answer nothing in this workspace could
    # check both came back `"gate": null`, and the DTO's own comment says None is
    # never a pass — so a client obeying the contract renders them identically.
    # This predicate already existed twenty lines below; its value was discarded.
    checkable = _has_measured_evidence(project_id, profile)
    if spoken:
        # Every agent-authored answer the user sees passes the gate — but only
        # where there is something to check it against.
        if checkable:
            # Also off the loop: the gate re-reads every persisted step's stdout
            # and re-derives figures from them. Cheap per claim, not cheap on a
            # project with a hundred steps, and it ran on the event loop.
            spoken, gate = await asyncio.to_thread(
                _gate_reply, project_id, spoken, profile
            )
        parts.insert(len(refusals), Part("prose", spoken))
    elif compose and not any(p.text.strip() for p in parts):
        # Nothing to show. Either no model at all, or the composition came back
        # empty (observed live: HTTP 200, empty completion) — and an empty reply
        # is the "hi produced silence" failure this route exists to prevent. A
        # status line, not an imitation of an answer: the keyword router that
        # used to stand in here was wrong for every phrasing nobody enumerated
        # and read exactly like comprehension.
        parts.insert(len(refusals), Part("status", u.degraded_note or (
            "My language model returned nothing for that turn. Say it again and "
            "I'll retry — nothing about your workspace has changed."
        )))
    elif not u.readable and u.degraded_note:
        # SAY SO EVEN WHEN SOMETHING ELSE ANSWERED. `understanding.method ==
        # "unavailable"` was reported in the JSON body and rendered nowhere, so
        # a workspace whose every turn was being refused arithmetically looked
        # like a workspace that was simply answering badly. A turn nothing read
        # is a turn the user has to be told about, whatever else is in the reply.
        parts.append(Part("status", u.degraded_note))

    # SAID BY THE HARNESS, NOT DELEGATED TO THE WRITER. Same carrier as the
    # refusal below and the degraded note above: a status part, joined into
    # `reply`, persisted with the message. Guarded on `small_talk` only --
    # unlike the refusal, this is about THIS turn's own measurement, so there
    # is nothing to repeat on a later one and no tail to bound.
    for _caveat in measured_caveats:
        parts.append(Part("status", _caveat))

    # AN EMPTY PANEL IS NOT AN EMPTY WORKSPACE, AND IT USED TO READ LIKE ONE.
    # `shown` is derived ONCE and used twice -- here and in the response -- so
    # the sentence and the panel can never describe different derivations.
    #
    # The bar: every result block becomes a durable artifact OR an explicit
    # refusal. The first half holds (148 of 148 renderable runs render); the
    # second half was SILENCE. See `_refused_measurements` for the counts and
    # for why a refused figure must stay unrendered.
    #
    # THREE CONDITIONS, AND THE THIRD IS WHAT STOPS THIS BEING A LIFETIME TAIL.
    # It speaks only where the reader is actually looking at an emptiness this
    # explains: the turn is about the work, the panel has nothing in it, and
    # something was refused. A workspace that has one renderable table has a
    # non-empty panel and this stays quiet -- the criterion is met there by the
    # artifact. Repeating a running total on every turn forever is its own
    # defect and this product has shipped it once already.
    # ponytail: a count, not a list. If a reader ever needs to know WHICH
    # figure was refused, the steps already carry it and that is a read path,
    # not another sentence here.
    shown = _artifacts_for(project_id)
    delivery_task = (
        str(pending_delivery["task"])
        if continuing_delivery else message
    )
    chart_requested = visualization.wants_a_picture(delivery_task)
    if chart_requested:
        reason = (
            "No verified dataset is attached yet; a source shortlist is not a chart."
            if not profile else
            "This turn did not produce a chart from the attached dataset."
        )
        parts.append(Part("status", f"The requested visualization has not been produced. {reason}"))
    if not shown and not small_talk:
        _refused = _refused_measurements(project_id)
        if _refused:
            parts.append(Part("status", (
                f"{_refused} measurement{'' if _refused == 1 else 's'} in this "
                f"workspace printed a result and could not be re-derived from "
                f"the file it claimed to read, so {'it was' if _refused == 1 else 'they were'} "
                f"refused as evidence and {'is' if _refused == 1 else 'are'} not "
                f"shown. Nothing was lost — the figures are still in the step "
                f"output — but nothing here will cite them."
            )))

    # WHAT THIS TURN CONCLUDED — measured, unverified, or never attempted.
    #
    # ONE READER of three carriers that already exist, not a fourth carrier.
    # `parts` says whether anything was composed, `gate` is the authority
    # wherever it ran, `checkable` says whether it COULD have run, and the
    # refusal/status parts above already carry the "I can't do this" sentence in
    # full. The precedence is stated once, in `converse.conclusion`, and this is
    # its only call site.
    #
    # APPENDED AFTER THE GATE ON PURPOSE. A disclosure that went through
    # `_gate_reply` would be judged as if the harness had claimed it, and a
    # sentence about the absence of evidence is not a claim about the data.
    #
    # `small_talk` is the route's own already-enforced "is this turn about the
    # work at all", and it is read here for the reason its own comment gives:
    # the intent kinds are contaminated by the presence of a dataset.
    # ponytail: one flag; if a capability question ("what can you do here?")
    # proves noisy in the field, that is a second flag here and not a new rule.
    _kind, _said = converse_modes.conclusion(
        gate, composed=bool(spoken), checkable=checkable, about_the_work=not small_talk
    )
    parts.append(Part(_kind, _said))

    plan_id = None
    if the_plan:
        # A plan is a PRE-REGISTRATION, so it is stored the moment it is shown
        # and before anything is executed. It used to be handed to the response
        # and dropped, which made "we predicted this in advance" unfalsifiable.
        plan_id = store.save_plan(project_id, the_plan, run_id=None)
        delivery_tasks.link_plan(project_id, delivery_request_id, plan_id)
        the_plan = {**the_plan, "planId": plan_id}

    reply = "\n\n".join(p.text for p in parts if p.text.strip())

    if reply:
        # `offered` travels WITH the message, not only in this response body.
        # The probed shortlist is part of the reply — it is what the user picks
        # from — so a reload used to lose the links and the client kept a
        # parallel copy in localStorage to paper over it.
        # THE KIND TRAVELS WITH THE MESSAGE, not only in this response body.
        # It rode on `parts` alone, so the badge died on reload while the
        # SENTENCE survived inside `content` — the reader was told on the turn
        # and never again. Same fix, same reason, as `offered` above.
        agent_message = store.append_message(
            project_id, "agent", reply, offered=offered, conclusion=_kind)
        persisted.append(agent_message)
        for request_id in ({user_message_id} if new_tasks else set()) | related_ids:
            delivery_tasks.link_response(project_id, request_id, agent_message["id"])
        if gate:
            # Keyed on the message so the UI can explain a defaced or withheld
            # reply after a reload: project_messages joins it back on.
            store.save_gate_result(
                project_id, agent_message["id"], {**gate, "finding_id": agent_message["id"]}
            )
            # The freshly-inserted row predates the gate write, so carry the
            # verdict on the copy the client renders this turn.
            agent_message["gate"] = gate

        # THE QUESTION IS RECORDED, so the next turn can rejoin an answer to it.
        # Measured before this existed: 0 rows anywhere in the store recorded
        # that a question had ever been asked, which is why an answer had
        # nothing to BE an answer to. `task` is the turn this question blocked
        # -- the thing the transport never carried -- and `_resumed or message`
        # keeps it intact when one question leads to another.
        #
        # Guarded and quiet, the same trade `_record_workspace_state` makes: a
        # record of the turn must never be able to fail the turn.
        if u.clarify_question and not small_talk:
            try:
                store.save_socratic(
                    project_id, _clarify.STORE_KIND,
                    _clarify.pending(
                        _clarify.Question.from_dict(u.clarify_question),
                        task=_resumed or message,
                        asked_in_message=agent_message["id"],
                    ),
                )
            except Exception:
                logger.warning("could not journal the clarify question", exc_info=True)
        if chart_requested:
            store.save_socratic(project_id, pending_kind, {
                "task": delivery_task,
                "requestMessageId": delivery_request_id,
            })
        elif pending_delivery.get("task"):
            store.save_socratic(project_id, pending_kind, {})

    return {
        "projectId": project_id,
        "understanding": u.to_dict(),
        "context": ctx.to_dict(),
        "sources": mentions.to_dict(),
        "resources": refs.as_dict(),
        # Probed candidates awaiting the user's approval. Not downloaded.
        "offered": offered,
        "boundary": boundary.to_dict(),
        "ethics": ethics_decision.to_dict(),
        "screening": screening.to_dict(),
        # What this workspace now remembers about them, and what they retracted.
        "memory": mem.to_dict(),
        "style": style.to_dict(),
        # The typed pieces this reply was assembled from, so a client can render
        # a refusal as a refusal instead of parsing it out of a paragraph.
        # A CONCLUSION WITH NO SENTENCE IS STILL A CONCLUSION. Every other part
        # is dropped when it has nothing to say, because it IS its text; a
        # conclusion part is its KIND, and the states that say nothing —
        # `measured`, and an `unverified` the badge already explains — are
        # exactly the ones a client most needs named. `reply` still skips them,
        # so a certified turn's composed bytes are unchanged.
        "parts": [
            {"kind": p.kind, "text": p.text} for p in parts
            if p.text.strip() or p.kind in converse_modes.CONCLUSION_KINDS
        ],
        "plan": the_plan,
        "planId": plan_id,
        "reply": reply,
        #: GateResult.to_dict() for the composed prose, or None when the gate
        #: could not run. None is never a pass — the UI must show no badge.
        "gate": gate,
        # The persisted rows, so the client renders the same transcript the
        # store holds instead of keeping a parallel copy in React state that
        # disappears on reload.
        "messages": persisted,
        # A PROPOSAL, not a trigger. The client shows the plan and waits for
        # the user to confirm before any sandbox time is spent.
        # What was actually offered. `needs_analysis and profile` said "yes" on
        # turns where no plan was filed at all — a refused export, small talk
        # the classifier upgraded, a forecast the data cannot support — and the
        # client showed a run affordance for a plan that does not exist.
        "shouldInvestigate": bool(the_plan),
        #: A question the user can answer BY CHOOSING, when the turn was too
        #: underdetermined to act on. Validated by `engines.clarify` before it
        #: gets here: 2-4 options that lead to different work, a stated reason
        #: the harness could not decide alone, and `allowsOther` so a fixed
        #: list is never a claim that the options are exhaustive.
        #:
        #: None on most turns, and None is not "no question" — it means nothing
        #: blocked the turn. The prose form is already inside `reply`, so a
        #: client that ignores this field loses the buttons and not the
        #: question.
        #: Renderable tables derived from MEASURED step output — never written
        #: by the model. `engines/artifacts` reads the
        #: `<<<LABRYNN_RESULT>>>` blocks a sandbox script printed, which is the
        #: channel `agent_loop._ground_sandbox_result` already re-derives from
        #: the raw file independently, so a number reaching a table here has
        #: been measured twice by construction.
        #:
        #: [] when the run measured nothing, and that is the common case. The
        #: client must render nothing rather than an empty table: a research
        #: tool that shows a table shape whenever asked has taught its reader
        #: that the shape means nothing.
        #:
        #: DERIVED ONCE, above, where the refusal sentence reads the same list.
        #: This was a second call to `_artifacts_for` on every turn, and two
        #: derivations of one fact are how a panel and the sentence beside it
        #: start to disagree.
        "artifacts": shown,
        "clarify": u.clarify_question if not small_talk else None,
        #: Set when the model offered a choice and it was REFUSED — a column
        #: that does not exist, no stated blocker, an "Other" it wrote itself.
        #: Surfaced rather than swallowed so "the model keeps failing this
        #: contract" is observable instead of invisible.
        "clarifyRefused": u.clarify_refused if not small_talk else None,
    }
