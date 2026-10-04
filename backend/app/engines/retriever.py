"""Research memory retrieval — SQLite FTS5 lexical search, offline by default.

WHY THIS SHAPE
--------------
The previous implementation kept three Python lists in module memory and scored
with ``sum(1 for t in tokens if t in text)``. Two fatal problems: every project's
memory vanished on restart while the real rows sat in SQLite, and substring
counting is not a relevance function (a 2000-char step body beats a precise
one-line finding on token count alone).

This version indexes into SQLite next to the data it describes and ranks with
BM25. That choice is deliberate, not a cost compromise:

  * BM25 is *computed from the stored bytes*. It cannot fabricate. It needs no
    API key. It behaves identically with and without a model configured, which
    is exactly the harness rule.
  * A lexical channel returns ZERO ROWS when nothing matches. A dense channel
    always returns its nearest neighbour, however far away — that is a
    fabrication surface, not a retrieval result. ``NOT_FOUND`` is a feature.
  * Agent-issued queries are keyword-shaped (column names, ``pearson_r``,
    ``<<<LABRYNN_RESULT>>>``, run ids), which is precisely the query class where
    embeddings underperform BM25.

Three signals are fused, all of them facts already on the row:

    final = lexical_norm * trust_multiplier * recency_multiplier

    lexical_norm       BM25 from FTS5, max-normalised per query (0..1]
    trust_multiplier   provenance tier x stored confidence, clamped to [0.50, 1]
    recency_multiplier exponential decay, clamped to [0.82, 1]

The clamps are load-bearing and the two ranges are chosen so one specific
invariant holds arithmetically, not by luck:

    worst measured row  0.875 * 0.82 = 0.7175  >  0.70  best llm-authored row

i.e. no amount of decay can push a *measured* memory below a *model-authored*
one at equal lexical relevance. (The 'user' tier sits between them and is not
decay-proof against either — stated here rather than implied.) Both multipliers
stay well above zero, so freshness reorders near-equal matches but can never
promote a weak lexical match over a strong one. Every result carries its
per-signal components so the arithmetic is auditable and testable.

Retrieval escalates through a deterministic six-level query ladder (phrase → AND
→ OR → prefix → substring → nothing) and reports the level that fired. "Matched
at level 5 (substring only)" is honest confidence information; a silently
degraded top hit is the fabrication bug wearing a disguise.

LLM involvement is strictly optional and additive, never on the critical path:
  * ``enrich_keywords()`` writes aliases into the ``keywords`` column only —
    never into ``title``/``body``. Same SQL, same ranking code, better recall.
  * ``search(rerank=True)`` lets a model permute an already-retrieved candidate
    set. It cannot add, invent, or remove a result, and it is skipped entirely
    (with a recorded reason) whenever the model layer returns no result.

Both go through ``LabrynnLLM.complete()`` — the one choke point that enforces
the budget, counts tokens, applies the schema and reports degradation. Neither
raises, and with no key configured both report `res.reason` and keep the lexical
answer, which is the normal path today.
"""
from __future__ import annotations

import json
import logging
import math
import re
import sqlite3
import threading
import time
from typing import Any, Optional

from app import store
from app.engines.llm import (
    Budget,
    CompletionResult,
    LabrynnLLM,
    PromptPlan,
    extract_json,
    turn_scope,
)

logger = logging.getLogger("labrynn.retriever")

# --- Fusion constants ------------------------------------------------------
# Exposed as module constants so they are tunable and assertable from tests
# rather than buried as magic numbers inside the scoring loop.
TRUST_TIERS = {"measured": 1.0, "user": 0.7, "llm": 0.4}
TRUST_FLOOR = 0.5        # trust multiplier ranges [TRUST_FLOOR, 1.0]
RECENCY_FLOOR = 0.82     # recency multiplier ranges [RECENCY_FLOOR, 1.0];
                         # see the module docstring for why 0.82 and not lower
HALF_LIFE_HOURS = 168.0  # one week; ~= the 0.995/hour decay from Generative Agents
SCORE_FLOOR = 0.15       # drop hits below this fraction of the best hit's score
MMR_LAMBDA = 0.7         # relevance vs. novelty in the dedup pass
# FTS5 column weights, positional: title, body, keywords, ident.
BM25_WEIGHTS = (8.0, 1.0, 3.0, 10.0)
CANDIDATE_MULTIPLIER = 6  # rescoring pool size relative to k
STOPWORD_DF = 0.6         # term in >60% of docs is a stopword...
STOPWORD_MIN_DOCS = 10    # ...but only once the corpus is big enough to tell
MAX_INDEXED_CHARS = 20000  # ponytail: hard cap per field; a 20k+ stdout loses its
                           # tail from the index. Chunk rows if that ever bites.

# Version of the DOCUMENT SHAPE `_DOC_BUILDERS` produces. Bump it whenever a
# builder changes what it puts in title/body/keywords/payload, because `_sync`'s
# anti-join is by (project_id, kind, ref_id): without a version, a row indexed
# by an older builder is never looked at again and `rebuild()` only re-shadows
# the same stale `mem.body` into FTS. That is not hypothetical -- v0 indexed a
# step's `codeSnippet` into the searchable body, so removing it from `_step_doc`
# closed the leak for new rows and left every existing database handing back
# generated source. Bumping this re-reads the stored payload and rewrites the row.
#   0 -> 1: `codeSnippet`/`agentAction` out of a step's body AND out of the
#           stored payload.
#   1 -> 2: the model's own `description` out of a STEP's body. Same mechanism
#           as 0 -> 1 and for the same reason: the 15 step rows already in the
#           live index each open with one model's sentence, and a fix that only
#           reached new rows would leave every existing database replaying them.
DOC_VERSION = 2

# Keys never copied into `mem.payload`. `search()` returns the stored payload
# verbatim on every hit (see the envelope built in `search`), so a key left here
# is handed to every consumer of retrieval. Generated source is never shown in
# this product -- tests/test_no_code_leaves.py records the router version of the
# same bug -- and `agentAction` carries the code a second time under `args`.
# `_step_doc` keeps code out of the INDEXED text; this keeps it out of the
# ENVELOPE, which is the other half of the same door.
REDACTED_PAYLOAD_KEYS = ("codeSnippet", "agentAction")

# The status a hypothesis carries when NOTHING has tested it yet. Exported
# because a reader of the row has to tell "a gate looked and said no" from "no
# gate has looked", and inventing a verdict for the second is a fabrication.
# One definition, set here, read by `app.engines.recall`.
UNTESTED_STATUS = "untested"

# Tokens keep ._-/: so `torch.nn.functional`, `ERR_SSL_MISMATCH` and `run_id=3f2a`
# survive as single terms. Default unicode61 would shred them into noise.
_TOKENIZE = "unicode61 remove_diacritics 0 tokenchars '._-/:'"
_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./:\-]*")
_QUOTED_RE = re.compile(r'"([^"]+)"')

# Schemas for the two OPTIONAL model-assisted layers. Both are enforced by the
# LLM layer's local validator, so a malformed answer arrives as `not res.ok`
# rather than as a shape the caller has to defend against by hand.
_RERANK_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["order"],
    "properties": {"order": {"type": "array", "items": {"type": "integer"}}},
}
_KEYWORDS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["keywords"],
    "properties": {"keywords": {"type": "array", "items": {"type": "string"}}},
}


def _listed(data: Any, key: str) -> list[Any]:
    """Pull the list out of {"key": [...]}, or accept a bare [...] .

    The schema path always yields the object; the injected-model seam can yield
    the bare array, and neither is worth a second parser.
    """
    if isinstance(data, dict):
        data = data.get(key)
    return data if isinstance(data, list) else []

_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS mem (
    id          INTEGER PRIMARY KEY,
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    run_id      TEXT,
    kind        TEXT NOT NULL,
    ref_id      TEXT NOT NULL,
    created_at  REAL NOT NULL,
    source      TEXT NOT NULL DEFAULT 'llm',   -- 'measured' | 'user' | 'llm'
    confidence  REAL,
    status      TEXT,
    title       TEXT NOT NULL DEFAULT '',
    body        TEXT NOT NULL DEFAULT '',
    keywords    TEXT NOT NULL DEFAULT '',
    ident       TEXT NOT NULL DEFAULT '',
    enriched    INTEGER NOT NULL DEFAULT 0,
    payload     TEXT,
    doc_version INTEGER NOT NULL DEFAULT 0,
    UNIQUE(project_id, kind, ref_id)
);
CREATE INDEX IF NOT EXISTS idx_mem_project ON mem(project_id, created_at DESC);
"""

# External-content FTS5: one copy of the text lives in `mem`, the indexes carry
# only postings. Triggers keep them in sync, so every writer gets indexing for
# free and `rebuild()` can repair drift.
_FTS_SCHEMA = f"""
CREATE VIRTUAL TABLE IF NOT EXISTS mem_fts USING fts5(
    title, body, keywords, ident,
    content='mem', content_rowid='id',
    tokenize="{_TOKENIZE}",
    prefix='2 3'
);
CREATE VIRTUAL TABLE IF NOT EXISTS mem_tri USING fts5(
    title, body, keywords, ident,
    content='mem', content_rowid='id',
    tokenize="trigram"
);
CREATE VIRTUAL TABLE IF NOT EXISTS mem_vocab USING fts5vocab(mem_fts, row);

CREATE TRIGGER IF NOT EXISTS mem_ai AFTER INSERT ON mem BEGIN
    INSERT INTO mem_fts(rowid, title, body, keywords, ident)
        VALUES (new.id, new.title, new.body, new.keywords, new.ident);
    INSERT INTO mem_tri(rowid, title, body, keywords, ident)
        VALUES (new.id, new.title, new.body, new.keywords, new.ident);
END;
CREATE TRIGGER IF NOT EXISTS mem_ad AFTER DELETE ON mem BEGIN
    INSERT INTO mem_fts(mem_fts, rowid, title, body, keywords, ident)
        VALUES ('delete', old.id, old.title, old.body, old.keywords, old.ident);
    INSERT INTO mem_tri(mem_tri, rowid, title, body, keywords, ident)
        VALUES ('delete', old.id, old.title, old.body, old.keywords, old.ident);
END;
CREATE TRIGGER IF NOT EXISTS mem_au AFTER UPDATE ON mem BEGIN
    INSERT INTO mem_fts(mem_fts, rowid, title, body, keywords, ident)
        VALUES ('delete', old.id, old.title, old.body, old.keywords, old.ident);
    INSERT INTO mem_tri(mem_tri, rowid, title, body, keywords, ident)
        VALUES ('delete', old.id, old.title, old.body, old.keywords, old.ident);
    INSERT INTO mem_fts(rowid, title, body, keywords, ident)
        VALUES (new.id, new.title, new.body, new.keywords, new.ident);
    INSERT INTO mem_tri(rowid, title, body, keywords, ident)
        VALUES (new.id, new.title, new.body, new.keywords, new.ident);
END;
"""

_READY_LOCK = threading.Lock()
# Keyed by database path, not a single boolean: tests repoint WORKSPACE_ROOT at a
# temp directory, and a process-wide flag would skip schema creation on the new
# file and then fail with "no such table".
_READY: dict[str, bool] = {}


def _ensure(conn: sqlite3.Connection) -> bool:
    """Create the memory tables. Returns True if FTS5 is usable on this build."""
    key = str(store.db_path())
    cached = _READY.get(key)
    if cached is not None:
        return cached
    with _READY_LOCK:
        cached = _READY.get(key)
        if cached is not None:
            return cached
        conn.executescript(_SCHEMA)
        try:
            # `CREATE TABLE IF NOT EXISTS` is a no-op on a store that already
            # has `mem`, so a column added after the first release reaches an
            # existing database only through here. Default 0 = "indexed by a
            # builder older than DOC_VERSION", which is what makes `_sync`
            # re-read those rows exactly once.
            conn.execute("ALTER TABLE mem ADD COLUMN doc_version INTEGER NOT NULL DEFAULT 0")
        except sqlite3.OperationalError:
            pass  # already there
        try:
            conn.executescript(_FTS_SCHEMA)
            has_fts = True
        except sqlite3.OperationalError as exc:
            # Documented fallback, not a silent downgrade: some CPython builds
            # ship sqlite3 without ENABLE_FTS5. Ranking then runs in Python.
            logger.warning("FTS5 unavailable (%s); using the Python BM25 fallback", exc)
            has_fts = False
        _READY[key] = has_fts
        return has_fts


def rebuild() -> None:
    """Repair FTS/content drift. A desynced index is a silent recall hole.

    This re-shadows `mem` into the FTS tables; it does NOT re-read the stored
    payloads, so it cannot fix a row whose `mem.body` was built by an older
    document builder. That is `sync_project`'s `DOC_VERSION` pass.
    """
    with store.connect() as conn:
        if not _ensure(conn):
            return
        conn.execute("INSERT INTO mem_fts(mem_fts) VALUES('rebuild')")
        conn.execute("INSERT INTO mem_tri(mem_tri) VALUES('rebuild')")


# ---------------------------------------------------------------------------
# Text extraction — every field below is copied from stored data, never invented
# ---------------------------------------------------------------------------
def _clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value)[:MAX_INDEXED_CHARS]


def _finding_doc(payload: dict[str, Any]) -> dict[str, Any]:
    fact = payload.get("factCheck") or {}
    confidence = payload.get("confidence")
    # Provenance, not a guess: findings are synthesised from a parsed sandbox
    # result block and fact-checked against the real stdout. A finding with no
    # evidence chain never earns the 'measured' tier.
    #
    # This was `or`, which contradicted the comment above and laundered trust:
    # isTruthCertified used to default to True, so a finding carrying no
    # evidence chain at all was promoted to 'measured' on an unset field. Both
    # conditions are now required, and at least one evidence trace must actually
    # be marked verified — an evidence chain that records only FAILURES is
    # evidence against the finding, not for it.
    chain = fact.get("evidenceChain") or []
    has_positive_evidence = any(
        isinstance(trace, dict) and trace.get("is_verified") for trace in chain
    )
    verified = bool(fact.get("isTruthCertified")) and has_positive_evidence
    return {
        "title": _clean(payload.get("title")),
        "body": " ".join(
            _clean(v)
            for v in (payload.get("description"), payload.get("metricImpact"), fact.get("evidenceSummary"))
            if v
        ),
        "keywords": " ".join(
            str(v) for v in (payload.get("columnRef"), fact.get("status")) if v
        ),
        "ident": " ".join(str(v) for v in (payload.get("id"), payload.get("columnRef")) if v),
        "source": "measured" if verified else "llm",
        "confidence": float(confidence) if isinstance(confidence, (int, float)) else None,
        "status": fact.get("status"),
    }


def _hypothesis_doc(payload: dict[str, Any]) -> dict[str, Any]:
    status = payload.get("status") or UNTESTED_STATUS
    confidence = payload.get("confidence")
    return {
        "title": _clean(payload.get("statement"))[:200],
        "body": " ".join(
            _clean(v) for v in (payload.get("statement"), payload.get("rationale")) if v
        ),
        "keywords": " ".join(
            str(v) for v in (status, payload.get("columnRef"), payload.get("targetColumn")) if v
        ),
        "ident": " ".join(str(v) for v in (payload.get("id"), payload.get("columnRef")) if v),
        # A tested hypothesis has been through the sandbox; an untested one is
        # still just a proposal, whoever wrote it.
        "source": "measured" if status in ("supported", "refuted") else "llm",
        "confidence": float(confidence) if isinstance(confidence, (int, float)) else None,
        "status": status,
    }


def _measured_output(payload: dict[str, Any]) -> bool:
    """Is this row's stdout a MEASUREMENT, or narration?

    NOT the same question as `store.is_admissible_step`, and conflating them
    was wrong -- two tests written before this said so and they were right:

      * `store.is_admissible_step` asks "may this output be CITED as
        evidence", and denies a row whose `groundingKind` key is MISSING
        because that is legacy history with no provenance recorded. Its own
        comment states the rule: *"a MISSING key is legacy history, a key
        present and empty is the guard doing its job on a refused
        measurement."*
      * This asks "measurement or narration", which is what `recall`'s
        `[measured output]` / `planned step` labels mean. A real tool's stdout
        IS a measurement whether or not provenance was stamped on it, and
        `test_a_step_with_real_output_is_still_recalled_as_a_measurement`
        pins exactly that with a hand-written row that carries no key.

    So only the SECOND of those two shapes is excluded here: a row the harness
    itself REFUSED, which is `groundingKind` present and falsy. A refusal has
    stdout -- the harness's own refusal text -- so `bool(stdout)` alone called
    it measured, and `recall` handed it to the next prompt under "WHAT THIS
    WORKSPACE ALREADY ESTABLISHED". The content is self-describing ("FINISH
    REFUSED by the evidence gate (the harness, not you)") so no reader was
    told the figure held; the LABEL was wrong, and a label is what a later
    reader believes.

    A MISSING key keeps the old reading, deliberately. Narrowing further than
    the defect would relabel every legacy row as narration, which is the
    over-refusal direction a freshly tightened rule always leaves untested.
    """
    if "groundingKind" in payload and not payload.get("groundingKind"):
        return False
    return bool(payload.get("stdout"))


def _step_doc(payload: dict[str, Any]) -> dict[str, Any]:
    stdout = payload.get("stdout")
    return {
        "title": _clean(payload.get("title")),
        # `codeSnippet` used to be indexed here, and that made this table a new
        # exfiltration path for generated source: `search()` returns `snippet()`
        # over `body`, so a query matching a variable name handed back the
        # program that produced the result. The product rule is that code is
        # never shown (tests/test_no_code_leaves.py records the router version of
        # this same bug), and an index is not an exception to it. Nothing is lost
        # for retrieval either: the STDOUT is the measurement, the code is the
        # means, and matching a step on its code recalls how something was done
        # rather than what was found. The stored PAYLOAD is the other half of
        # this door (`REDACTED_PAYLOAD_KEYS`), and DOC_VERSION is what carries
        # both halves back onto rows an older builder already wrote.
        #
        # `description` USED TO BE HERE TOO, AND IT IS THE MODEL'S OWN PROSE.
        # `api.workflows._loop_step_record` files `step.thought` -- one model's
        # sentence about its own reasoning -- as the persisted step's
        # `description`, so this line put that sentence in the searchable body,
        # `search()` handed it back as the matched `snippet()`, and `recall`
        # rendered it into the NEXT run's prompt under
        # `matched: "..."`, beneath a label that says `[measured output]`.
        # MEASURED, on the three-model acceptance fixture: run 2 and run 3, on
        # a different model, both received run 1's
        # `"I think [the] guarding is [the] interesting part here..."`. The
        # switch closes HISTORY completely (BUILD_SWITCH PART 12.1), so this
        # was the route one model's reasoning took to another model's prompt,
        # and it is the same defect as indexing `codeSnippet` above: a field
        # that is legitimate on the ROW is not thereby legitimate in the INDEX.
        # It is not the last piece of model prose in this index -- a finding is
        # model-authored and crosses on purpose, carrying its gate's verdict,
        # and `_message_doc` below indexes an assistant turn as "said in this
        # workspace". What separates a step's thought from both is that the
        # label above it (`recall._KIND_LABEL`) reads "measured output".
        #
        # NOTHING MEASURED IS LOST. The stdout IS the measurement, the thought
        # is the narration about it; `title` still carries the tool name and
        # `keywords`/`ident` the step type, so "we already ran profile_dataset
        # here" is still recallable. A step with no stdout now has an empty
        # body, which is the correct amount of narration to index: none. The
        # ROW is untouched -- `ChatPanel.AgentMessage` renders
        # `step.description` and this is not a UI change.
        "body": _clean(stdout) if stdout else "",
        "keywords": _clean(payload.get("type")),
        "ident": " ".join(str(v) for v in (payload.get("id"), payload.get("type")) if v),
        # THE ONE PREDICATE, NOT A FOURTH COPY OF IT. This read
        # `"measured" if stdout else "llm"` -- real subprocess output is
        # measured, a step with no stdout is narration -- which is true of
        # every row EXCEPT the one the harness itself refused.
        #
        # MEASURED, and it became reachable the day a refusal started leaving a
        # step row: a refused `finish` HAS stdout (the harness's own refusal
        # text), so `sync_project` indexed it and `recall` rendered it into the
        # next prompt under "[measured output]" and the header "WHAT THIS
        # WORKSPACE ALREADY ESTABLISHED THAT BEARS ON THIS TURN". The CONTENT is
        # honest and self-describing -- it opens "FINISH REFUSED by the evidence
        # gate (the harness, not you)" and carries the gate's verdict -- so no
        # reader was told the refused figure was established. The LABEL was
        # wrong, and a label is what a later reader believes.
        #
        # NARROWED TO THE DEFECT, after two existing tests refuted the wider
        # rule. Asking `store.is_admissible_step` outright also denies a row
        # whose `groundingKind` key is MISSING -- legacy history -- and that
        # relabels a real tool's output as narration. "May this be cited as
        # evidence" and "is this a measurement" are different questions. See
        # `_measured_output`.
        #
        # `stdout` still gates the BODY above, which is right for a different
        # reason: a row with no output has nothing to index.
        "source": "measured" if _measured_output(payload) else "llm",
        "confidence": None,
        "status": payload.get("type"),
    }


def _message_doc(role: str, content: str, message_id: str) -> dict[str, Any]:
    return {
        "title": f"{role} message",
        "body": _clean(content),
        "keywords": role,
        "ident": message_id,
        "source": "user" if role == "user" else "llm",
        "confidence": None,
        "status": role,
    }


_DOC_BUILDERS = {"finding": _finding_doc, "hypothesis": _hypothesis_doc, "step": _step_doc}


# ---------------------------------------------------------------------------
# Query construction ladder
# ---------------------------------------------------------------------------
def _tokens(text: str) -> list[str]:
    out = []
    for raw in _TOKEN_RE.findall(text or ""):
        tok = raw.strip("._-/:").lower()
        if tok:
            out.append(tok)
    return out


def _is_identifier(tok: str) -> bool:
    """Identifier-shaped tokens are the ones exact matching helps most."""
    if any(c in tok for c in "._/:-"):
        return True
    return any(c.isdigit() for c in tok) and any(c.isalpha() for c in tok)


def _q(tok: str) -> str:
    """Quote a token for an FTS5 MATCH expression."""
    return '"' + tok.replace('"', '""') + '"'


def _doc_freq(conn: sqlite3.Connection, terms: list[str], has_fts: bool) -> dict[str, int]:
    """Per-term document frequency from fts5vocab.

    Corpus-wide (not per project) on purpose: this drives stopword and rarity
    decisions only. No document content crosses a project boundary from here.
    """
    if not terms or not has_fts:
        return {}
    try:
        rows = conn.execute(
            "SELECT term, doc FROM mem_vocab WHERE term IN (%s)" % ",".join("?" * len(terms)),
            terms,
        ).fetchall()
    except sqlite3.OperationalError:
        return {}
    return {r["term"]: int(r["doc"] or 0) for r in rows}


def _plan_ladder(query: str, conn: sqlite3.Connection, has_fts: bool) -> list[dict[str, Any]]:
    """Build the escalation plan. Each level is a superset of the one above it,
    so escalating can only add results, never lose the precise ones."""
    phrases = [p.strip() for p in _QUOTED_RE.findall(query) if p.strip()]
    toks = _tokens(_QUOTED_RE.sub(" ", query)) if phrases else _tokens(query)
    all_toks = list(dict.fromkeys(toks))  # de-dup, keep order

    total_docs = 0
    if has_fts:
        row = conn.execute("SELECT COUNT(*) AS c FROM mem").fetchone()
        total_docs = int(row["c"] or 0)
    df = _doc_freq(conn, all_toks, has_fts)

    # Stopwords are detected from the corpus, not a hardcoded English list —
    # "dataset" is a stopword here and is not one in general.
    content = [
        t
        for t in all_toks
        if len(t) > 1
        and not (total_docs >= STOPWORD_MIN_DOCS and df.get(t, 0) > STOPWORD_DF * total_docs)
    ]
    if not content:
        content = all_toks  # never produce an empty query by over-filtering

    rarest = sorted(content, key=lambda t: (df.get(t, 0), -len(t)))
    plan: list[dict[str, Any]] = []

    exact = phrases or [t for t in all_toks if _is_identifier(t)]
    if exact:
        plan.append(
            {
                "level": 1,
                "name": "phrase",
                "channel": "fts5",
                "match": " AND ".join(_q(p) for p in exact),
                "tokens": exact,
            }
        )
    if len(content) > 1:
        plan.append(
            {
                "level": 2,
                "name": "and",
                "channel": "fts5",
                "match": " AND ".join(_q(t) for t in content),
                "tokens": content,
            }
        )
    if content:
        plan.append(
            {
                "level": 3,
                "name": "or",
                "channel": "fts5",
                "match": " OR ".join(_q(t) for t in content),
                "tokens": content,
            }
        )
        prefixes = [t for t in rarest[:2] if len(t) >= 2]
        if prefixes:
            plan.append(
                {
                    "level": 4,
                    "name": "prefix",
                    "channel": "fts5",
                    "match": " OR ".join(_q(t) + "*" for t in prefixes),
                    "tokens": prefixes,
                }
            )
        substr = [t for t in rarest if len(t) >= 3][:1]
        if substr:
            plan.append(
                {
                    "level": 5,
                    "name": "substring",
                    "channel": "trigram",
                    "match": _q(substr[0]),
                    "tokens": substr,
                }
            )
    return plan


# ---------------------------------------------------------------------------
# Channels
# ---------------------------------------------------------------------------
_SELECT_COLS = (
    "m.id, m.project_id, m.run_id, m.kind, m.ref_id, m.created_at, m.source, "
    "m.confidence, m.status, m.title, m.body, m.payload"
)


def _fts_channel(
    conn: sqlite3.Connection, table: str, match: str, project_id: str, kinds, limit: int
) -> list[tuple[sqlite3.Row, float, str]]:
    weights = ", ".join(str(w) for w in BM25_WEIGHTS) if table == "mem_fts" else ""
    rank = f"-bm25({table}, {weights})" if weights else f"-bm25({table})"
    kind_sql, kind_params = ("", [])
    if kinds:
        kind_sql = " AND m.kind IN (%s)" % ",".join("?" * len(kinds))
        kind_params = list(kinds)
    sql = (
        f"SELECT {_SELECT_COLS}, {rank} AS lex, "
        # snippet() returns the ACTUAL matched span. A retrieved memory arrives
        # as a verifiable quote plus a row id, never a paraphrase.
        f"snippet({table}, -1, '[', ']', '…', 24) AS snip "
        f"FROM {table} JOIN mem m ON m.id = {table}.rowid "
        f"WHERE {table} MATCH ? AND m.project_id = ?{kind_sql} "
        f"ORDER BY lex DESC LIMIT ?"
    )
    try:
        rows = conn.execute(sql, [match, project_id, *kind_params, limit]).fetchall()
    except sqlite3.OperationalError as exc:
        # A malformed MATCH expression must not take the request down.
        logger.warning("FTS query failed (%s) for match=%r", exc, match)
        return []
    return [(r, float(r["lex"]), r["snip"] or "") for r in rows]


def _bm25_python(
    conn: sqlite3.Connection, mode: str, tokens: list[str], project_id: str, kinds, limit: int
) -> list[tuple[sqlite3.Row, float, str]]:
    """BM25 in Python for builds without FTS5. Same k1/b as SQLite's bm25()."""
    k1, b = 1.2, 0.75
    field_weight = {"title": 3, "body": 1, "keywords": 2, "ident": 3}
    sql = f"SELECT {_SELECT_COLS}, m.keywords, m.ident FROM mem m WHERE m.project_id = ?"
    params: list[Any] = [project_id]
    if kinds:
        sql += " AND m.kind IN (%s)" % ",".join("?" * len(kinds))
        params += list(kinds)
    rows = conn.execute(sql, params).fetchall()
    if not rows:
        return []

    bags, texts = [], []
    for r in rows:
        bag: list[str] = []
        for field, weight in field_weight.items():
            bag += _tokens(r[field] or "") * weight
        bags.append(bag)
        texts.append(f"{r['title'] or ''} {r['body'] or ''} {r['keywords'] or ''} {r['ident'] or ''}")

    n = len(rows)
    avgdl = sum(len(bag) for bag in bags) / n
    scored: list[tuple[sqlite3.Row, float, str]] = []
    for row, bag, text in zip(rows, bags, texts):
        lowered = text.lower()
        if mode == "and" and not all(t in bag for t in tokens):
            continue
        if mode == "substring" and not any(t in lowered for t in tokens):
            continue
        if mode == "prefix":
            hit = [t for t in tokens if any(w.startswith(t) for w in bag)]
        else:
            hit = [t for t in tokens if t in bag]
        if not hit and mode != "substring":
            continue
        dl = len(bag) or 1
        score = 0.0
        for t in hit or tokens:
            tf = sum(1 for w in bag if w == t) or (1 if mode == "substring" else 0)
            if not tf:
                continue
            df = sum(1 for other in bags if t in other) or 1
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            score += idf * (tf * (k1 + 1) / (tf + k1 * (1 - b + b * dl / avgdl)))
        if score <= 0:
            continue
        pos = min((lowered.find(t) for t in tokens if t in lowered), default=0)
        scored.append((row, score, text[max(0, pos - 40) : pos + 80].strip()))
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:limit]


# ---------------------------------------------------------------------------
# Fusion
# ---------------------------------------------------------------------------
def _trust_multiplier(source: Optional[str], confidence: Optional[float]) -> float:
    tier = TRUST_TIERS.get(source or "llm", TRUST_TIERS["llm"])
    if confidence is not None:
        # Stored confidence nudges within the tier; it can never lift an
        # llm-authored row into measured territory.
        tier *= 0.75 + 0.25 * max(0.0, min(1.0, float(confidence)))
    return TRUST_FLOOR + (1.0 - TRUST_FLOOR) * tier


def _recency_multiplier(created_at: float, now: float) -> float:
    age_hours = max(0.0, (now - float(created_at)) / 3600.0)
    decay = 0.5 ** (age_hours / HALF_LIFE_HOURS)
    return RECENCY_FLOOR + (1.0 - RECENCY_FLOOR) * decay


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _mmr(hits: list[dict[str, Any]], k: int) -> list[dict[str, Any]]:
    """Maximal Marginal Relevance on token-set Jaccard.

    Research memory is redundant by construction — the same finding is written
    by a step, a finding row and a chat message. No embeddings needed: the token
    sets are already there, and `max` (not mean) means near-duplicating any one
    already-selected item is enough to be penalised.
    """
    selected: list[dict[str, Any]] = []
    pool = list(hits)
    while pool and len(selected) < k:
        best_idx, best_val = 0, None
        for i, cand in enumerate(pool):
            penalty = max((_jaccard(cand["_tokens"], s["_tokens"]) for s in selected), default=0.0)
            val = MMR_LAMBDA * cand["score"] - (1 - MMR_LAMBDA) * penalty
            if best_val is None or val > best_val:
                best_idx, best_val = i, val
        selected.append(pool.pop(best_idx))
    return selected


# ONE upsert for both write paths. `_remember` (orchestrator writes) and
# `_insert` (the `_sync` anti-join) used to carry their own copy of this column
# list; the second one silently omitted `run_id` and did nothing on conflict,
# which is how a stale document survived every re-sync.
_MEM_UPSERT = (
    "INSERT INTO mem (project_id, run_id, kind, ref_id, created_at, source, "
    "confidence, status, title, body, keywords, ident, payload, doc_version) "
    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
    "ON CONFLICT(project_id, kind, ref_id) DO UPDATE SET "
    # COALESCE, not excluded.run_id: the sync path knows no run, and overwriting
    # a run-scoped row with NULL would lose which run wrote it.
    "run_id=COALESCE(excluded.run_id, mem.run_id), "
    "source=excluded.source, confidence=excluded.confidence, "
    "status=excluded.status, title=excluded.title, body=excluded.body, "
    "keywords=excluded.keywords, ident=excluded.ident, payload=excluded.payload, "
    "doc_version=excluded.doc_version"
)


def _mem_row(
    project_id: str,
    run_id: Optional[str],
    kind: str,
    ref_id: str,
    created_at: float,
    doc: dict[str, Any],
    payload: dict[str, Any],
) -> tuple:
    """Parameters for `_MEM_UPSERT`, with the payload redacted on the way in."""
    stored = {k: v for k, v in payload.items() if k not in REDACTED_PAYLOAD_KEYS}
    return (
        project_id,
        run_id,
        kind,
        ref_id,
        created_at,
        doc["source"],
        doc["confidence"],
        doc["status"],
        doc["title"],
        doc["body"],
        doc["keywords"],
        doc["ident"],
        json.dumps(stored, default=str),
        DOC_VERSION,
    )


class ResearchMemoryRetriever:
    """Project-scoped lexical memory over the SQLite store.

    Every public method is safe to call with no LLM configured; nothing here
    reaches the network unless a caller explicitly asks for reranking or
    keyword enrichment, and both degrade to a recorded no-op.
    """

    # -- write path ---------------------------------------------------------
    def _remember(
        self,
        project_id: str,
        kind: str,
        ref_id: str,
        doc: dict[str, Any],
        payload: dict[str, Any],
        run_id: Optional[str] = None,
        created_at: Optional[float] = None,
    ) -> None:
        if not project_id or not ref_id:
            logger.warning("Refusing to index %s with project_id=%r ref_id=%r", kind, project_id, ref_id)
            return
        with store.connect() as conn:
            _ensure(conn)
            # The project row must exist for the FK, and the FK is what makes
            # memory die with its project instead of leaking into the next one.
            conn.execute(
                "INSERT INTO projects (id, name) VALUES (?, ?) ON CONFLICT(id) DO NOTHING",
                (project_id, project_id),
            )
            conn.execute(
                _MEM_UPSERT,
                _mem_row(
                    project_id,
                    run_id,
                    kind,
                    ref_id,
                    created_at if created_at is not None else time.time(),
                    doc,
                    payload,
                ),
            )

    def index_finding(self, finding: dict[str, Any], project_id: str, run_id: Optional[str] = None) -> None:
        self._remember(project_id, "finding", str(finding.get("id") or ""), _finding_doc(finding), finding, run_id)

    def index_hypothesis(self, hypothesis: dict[str, Any], project_id: str, run_id: Optional[str] = None) -> None:
        # ponytail: one connection per hypothesis. Orchestrator writes ~5 per
        # node, which WAL handles fine; batch it if a node ever writes hundreds.
        self._remember(
            project_id, "hypothesis", str(hypothesis.get("id") or ""), _hypothesis_doc(hypothesis), hypothesis, run_id
        )

    def sync_project(self, project_id: str) -> int:
        """Index anything written straight to the store (steps, messages, and
        findings persisted by the API layer) that memory has not seen yet, or
        that it saw through an older `DOC_VERSION` of the document builders.

        Without this, retrieval would only ever see what flowed through
        index_finding/index_hypothesis — and the API writes findings by a
        different path than the orchestrator does.

        WHY THERE IS NO WRITE-TIME `index_step` / `index_message`
        --------------------------------------------------------
        This anti-join IS the indexing for both, and `search(sync=True)` runs it
        before every query, so a step or a message is indexed at the latest by
        the first read that could return it. Measured on the live store: `mem`
        already holds step and message rows, written by nothing but this.

        Adding a write-time hook in `store.append_step` / `append_message` would
        be a SECOND path that indexes the same rows, and the two would then have
        to agree about what a step's document looks like forever — the one fact
        enumerated twice that this codebase keeps paying for. It would also
        change the cost profile in the wrong direction: this pass is a single
        idempotent anti-join amortised over a read that was going to happen
        anyway, against one connection per append on the hot write path.

        STEPS ARE INDEXED, THEIR CODE IS NOT. A step's `stdout` is a real
        measurement and worth recalling ("pearson r = -0.2376" is the answer to
        a question someone will ask again); its `codeSnippet` is the means, and
        `_step_doc` keeps it out of the index for the reason recorded there.
        That guarantee is only as good as the RE-index: rows written before that
        rule existed still carry the code, which is why the anti-join below is
        by (ref_id, doc_version) and not by ref_id alone.
        """
        with store.connect() as conn:
            _ensure(conn)
            return self._sync(conn, project_id)

    def _sync(self, conn: sqlite3.Connection, project_id: str) -> int:
        # ponytail: full anti-join per search. Cheap at research-program scale
        # (hundreds of rows); add a per-project watermark if it ever shows up.
        indexed = 0
        for kind, table in (("finding", "findings"), ("hypothesis", "hypotheses"), ("step", "steps")):
            # `m.doc_version >= ?` is what makes this a RE-index and not just
            # an index: a row written by an older builder fails the EXISTS and
            # is read again. Without it the anti-join is "have I ever seen this
            # id", and a document-shape fix never reaches a database that
            # already exists.
            rows = conn.execute(
                f"SELECT s.id AS id, s.payload AS payload, "
                f"COALESCE(strftime('%s', s.created_at), strftime('%s','now')) AS ts "
                f"FROM {table} s WHERE s.project_id = ? AND NOT EXISTS ("
                f"  SELECT 1 FROM mem m WHERE m.project_id = s.project_id "
                f"  AND m.kind = ? AND m.ref_id = s.id AND m.doc_version >= ?)",
                (project_id, kind, DOC_VERSION),
            ).fetchall()
            for row in rows:
                try:
                    payload = json.loads(row["payload"]) if row["payload"] else None
                except json.JSONDecodeError:
                    payload = None
                if not isinstance(payload, dict):
                    continue
                doc = _DOC_BUILDERS[kind](payload)
                self._insert(conn, project_id, kind, str(row["id"]), doc, payload, float(row["ts"]))
                indexed += 1

        # Through the store. `messages` MOVES to JSONL and `mem`/`mem_fts` do
        # not, so this anti-join is the exact point where the two storage
        # layers will meet — and it belongs on the store side of that line,
        # where the migration rewrites one function instead of hunting a JOIN
        # out of the retriever.
        for row in store.messages_awaiting_index(project_id, DOC_VERSION):
            payload = {"id": row["id"], "role": row["role"], "content": row["content"]}
            doc = _message_doc(row["role"], row["content"] or "", str(row["id"]))
            self._insert(conn, project_id, "message", str(row["id"]), doc, payload, row["ts"])
            indexed += 1
        return indexed

    @staticmethod
    def _insert(
        conn: sqlite3.Connection,
        project_id: str,
        kind: str,
        ref_id: str,
        doc: dict[str, Any],
        payload: dict[str, Any],
        created_at: float,
    ) -> None:
        # DO UPDATE, not DO NOTHING: `_sync` now also selects rows whose stored
        # document is older than DOC_VERSION, and DO NOTHING would leave every
        # one of them exactly as the older builder wrote it.
        conn.execute(_MEM_UPSERT, _mem_row(project_id, None, kind, ref_id, created_at, doc, payload))

    # -- read path ----------------------------------------------------------
    def search(
        self,
        query: str,
        project_id: str,
        k: int = 5,
        kinds: Optional[list[str]] = None,
        rerank: bool = False,
        sync: bool = True,
    ) -> dict[str, Any]:
        """Project-scoped retrieval. Returns a self-describing result envelope.

        The envelope always reports how the answer was reached — ladder level,
        channel, whether reranking ran — so a caller can never mistake a level-5
        substring hit for a level-1 exact one, and NOT_FOUND is explicit.
        """
        trace: list[dict[str, Any]] = []
        envelope: dict[str, Any] = {
            "query": query,
            "projectId": project_id,
            "status": "NOT_FOUND",
            "ladderLevel": 6,
            "ladderName": "none",
            "ladderTrace": trace,
            "channelsUsed": [],
            "reranked": False,
            "rerankNote": None,
            "floor": SCORE_FLOOR,
            "enriched": False,
            "engine": None,
            "results": [],
        }
        if not project_id:
            # Every query is project-scoped. An unscoped search would leak one
            # project's research into another's context window.
            envelope["rerankNote"] = "project_id is required; no cross-project search is possible"
            logger.warning("search() called without a project_id; returning NOT_FOUND")
            return envelope
        if not (query or "").strip():
            envelope["rerankNote"] = "empty query"
            return envelope

        with store.connect() as conn:
            has_fts = _ensure(conn)
            if sync:
                self._sync(conn, project_id)
            envelope["engine"] = "fts5" if has_fts else "bm25py"
            limit = max(k * CANDIDATE_MULTIPLIER, 30)
            plan = _plan_ladder(query, conn, has_fts)

            raw: list[tuple[sqlite3.Row, float, str]] = []
            for level in plan:
                if has_fts:
                    table = "mem_fts" if level["channel"] == "fts5" else "mem_tri"
                    got = _fts_channel(conn, table, level["match"], project_id, kinds, limit)
                    channel = level["channel"]
                else:
                    mode = {"phrase": "and", "and": "and", "or": "or", "prefix": "prefix", "substring": "substring"}[
                        level["name"]
                    ]
                    got = _bm25_python(conn, mode, level["tokens"], project_id, kinds, limit)
                    channel = "bm25py"
                trace.append({"level": level["level"], "name": level["name"], "channel": channel, "hits": len(got)})
                # Keep the widest set, ties to the earliest (most precise) level.
                # Levels 1-4 nest (phrase < AND < OR < prefix) so escalating adds
                # results; level 5 (trigram substring) does NOT nest, so a
                # 1-hit substring pass must never replace a 2-hit OR pass.
                if len(got) > len(raw):
                    raw = got
                    envelope["ladderLevel"] = level["level"]
                    envelope["ladderName"] = level["name"]
                    envelope["channelsUsed"] = [channel]
                if len(raw) >= k:
                    break

            if not raw:
                return envelope

            now = time.time()
            best = max(r[1] for r in raw) or 1.0
            hits: list[dict[str, Any]] = []
            for row, lex, snip in raw:
                lex_norm = lex / best
                trust = _trust_multiplier(row["source"], row["confidence"])
                recency = _recency_multiplier(row["created_at"], now)
                score = lex_norm * trust * recency
                if score < SCORE_FLOOR:
                    continue
                try:
                    payload = json.loads(row["payload"]) if row["payload"] else None
                except json.JSONDecodeError:
                    payload = None
                hits.append(
                    {
                        "memId": row["id"],
                        "kind": row["kind"],
                        "refId": row["ref_id"],
                        "runId": row["run_id"],
                        "title": row["title"],
                        "snippet": snip,
                        "createdAt": row["created_at"],
                        "source": row["source"],
                        "status": row["status"],
                        "confidence": row["confidence"],
                        "score": round(score, 6),
                        "signals": {
                            "lexical": round(lex_norm, 6),
                            "trust": round(trust, 6),
                            "recency": round(recency, 6),
                            "bm25Raw": round(lex, 6),
                        },
                        "payload": payload,
                        "_tokens": set(_tokens(f"{row['title']} {row['body']}")),
                    }
                )

            if not hits:
                envelope["ladderLevel"] = 6
                envelope["ladderName"] = "none"
                return envelope

            hits.sort(key=lambda h: h["score"], reverse=True)
            hits = _mmr(hits, k)
            if rerank:
                hits, note = self._rerank(query, hits, project_id)
                envelope["reranked"] = note is None
                envelope["rerankNote"] = note
            for h in hits:
                h.pop("_tokens", None)
            envelope["status"] = "OK"
            envelope["results"] = hits
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM mem WHERE project_id = ? AND enriched = 1", (project_id,)
            ).fetchone()
            envelope["enriched"] = int(row["c"] or 0) > 0
            return envelope

    def search_similar_findings(
        self, query: str, top_k: int = 3, project_id: Optional[str] = None
    ) -> list[dict[str, Any]]:
        """Backwards-compatible finding search. Returns the stored payloads.

        project_id is optional only for signature compatibility: without one
        there is no safe answer, so this returns nothing rather than searching
        across every project on the machine.
        """
        if not project_id:
            logger.warning("search_similar_findings() without project_id returns [] (no unscoped search)")
            return []
        result = self.search(query, project_id, k=top_k, kinds=["finding"])
        return [h["payload"] for h in result["results"] if h.get("payload")]

    def get_project_history(self, project_id: str) -> dict[str, Any]:
        """Full project memory straight from the store — survives restarts now."""
        return {
            "hypotheses": store.project_hypotheses(project_id),
            "findings": store.project_findings(project_id),
            "experiments": store.project_models(project_id),
        }

    # -- optional, model-assisted layers ------------------------------------
    @staticmethod
    def _real_model():
        """Legacy raw-chat-model seam. Returns None in production.

        Production model access goes through LabrynnLLM.complete() (see
        ``_complete`` below), which is the single choke point where the budget,
        token accounting, schema enforcement and degradation reporting live.
        This hook stays only so a caller/test can inject a raw ``.invoke()``
        double; it resolves nothing itself, so no production path can slip past
        the layer through it.
        """
        # ponytail: injection seam, not a provider path. Delete with the two
        # legacy tests in tests/test_retriever.py that patch it.
        return None

    def _complete(self, scope: str, plan: PromptPlan, schema: dict[str, Any], max_calls: int) -> CompletionResult:
        """One model call for an OPTIONAL retrieval layer. Never raises.

        WHY THE LAYER: the two sites below used to hand-roll
        ``get_llm().invoke(prompt)`` plus a regex scrape for JSON, which bypassed
        the budget, counted no tokens, and reported nothing about how the answer
        was reached. complete() does the deterministic extraction, one-shot
        repair and honest ``reason`` for free; ``res.ok is False`` (the normal
        state with no key configured) is a plain instruction to keep the lexical
        answer.
        """
        legacy = self._real_model()
        if legacy is not None:
            text = str(getattr(legacy.invoke(plan.full_text()), "content", ""))
            # Same deterministic extractor the layer uses — not a second regex.
            return CompletionResult(
                ok=True, source="model", strategy="injected", text=text, data=extract_json(text)
            )
        return LabrynnLLM(scope=scope, temperature=0.0).complete(
            plan,
            schema=schema,
            # Optional layers get a small ceiling on purpose: retrieval is
            # already answered lexically before either of them runs.
            budget=Budget(max_total_tokens=40_000, max_calls=max_calls, scope=scope),
        )

    def _rerank(
        self, query: str, hits: list[dict[str, Any]], project_id: str = ""
    ) -> tuple[list[dict[str, Any]], Optional[str]]:
        """Let a model reorder an already-retrieved candidate set.

        It permutes, nothing else: any index it returns that is not in the
        candidate set is discarded, and anything it omits is appended in lexical
        order. The model can therefore change ranking but cannot invent, drop or
        alter a memory.
        """
        listing = "\n".join(
            f"{i}: [{h['kind']}] {h['title']} :: {(h['snippet'] or '')[:200]}"
            for i, h in enumerate(hits, start=1)
        )
        plan = PromptPlan(
            # Stable first so the cached prefix stays byte-identical across the
            # many searches one run issues; only query+listing change.
            stable=[
                "Rank retrieved research-memory entries by relevance to a query.\n"
                "Return the entry numbers you were given, most relevant first.\n"
                "Do not add, remove or invent entries."
            ],
            volatile=[f"Query: {query}\n\nEntries:\n{listing}"],
        )
        # A FRESH bucket per rerank. With a fixed label the ledger accumulates
        # for the life of the process, so max_calls=4 became a cap on the
        # fourth rerank this process ever did rather than on this one's repair
        # loop -- and `retriever` is a module-level singleton, so on a server it
        # never recovered short of a restart. Invisible by construction: the
        # docstring above says res.ok is False means "keep the lexical answer",
        # which is exactly what no-provider-configured looks like.
        with turn_scope(f"{project_id or 'unscoped'}/retriever.rerank") as scope:
            res = self._complete(scope, plan, _RERANK_SCHEMA, max_calls=4)
        if not res.ok:
            # No real model result -> the lexical order already IS the answer.
            return hits, f"no real model result; lexical order kept: {res.reason}"
        order = _listed(res.data, "order")
        if not order:
            return hits, "no real model result; lexical order kept: empty order returned"
        seen, ordered = set(), []
        for idx in order:
            if not (isinstance(idx, int) and not isinstance(idx, bool)):
                continue
            zero_based = idx - 1
            if 0 <= zero_based < len(hits) and zero_based not in seen:
                seen.add(zero_based)
                ordered.append(hits[zero_based])
        ordered += [h for i, h in enumerate(hits) if i not in seen]
        return ordered, None

    def enrich_keywords(self, project_id: str, limit: int = 20) -> dict[str, Any]:
        """Index-time enrichment: add aliases to the `keywords` column only.

        With no model this is a recorded no-op and retrieval is unaffected. With
        a model, the same SQL and the same ranking code get better recall — no
        re-index, no migration, no schema change when the model improves.
        Deliberately never writes title/body: a model must not be able to edit
        the record of what was measured.
        """
        enriched, reason = 0, "ok"
        # ONE bucket for the whole pass, minted fresh each pass. The pass-level
        # bound below is deliberate and is preserved; what changes is that the
        # bucket no longer outlives the pass. A fixed label made max_calls a
        # process-lifetime cap AND shared the bucket with _rerank, so a single
        # enrichment of 20 rows refused every rerank thereafter.
        with store.connect() as conn, turn_scope(f"{project_id}/retriever.enrich") as scope:
            _ensure(conn)
            rows = conn.execute(
                "SELECT id, title, body, keywords FROM mem WHERE project_id = ? AND enriched = 0 "
                "ORDER BY created_at DESC LIMIT ?",
                (project_id, limit),
            ).fetchall()
            for row in rows:
                plan = PromptPlan(
                    stable=[
                        "List 5-10 alternative search terms, synonyms and abbreviations "
                        "someone might use to find a research note."
                    ],
                    volatile=[f"Title: {row['title']}\nBody: {(row['body'] or '')[:1500]}"],
                )
                # One call per row; the shared scope means the budget bounds the
                # whole enrichment pass, not each row separately.
                res = self._complete(scope, plan, _KEYWORDS_SCHEMA, max_calls=limit + 2)
                if not res.ok:
                    reason = f"no real model result; deterministic keywords retained: {res.reason}"
                    break  # a budget refusal or missing provider will not fix itself mid-loop
                terms = [str(t) for t in _listed(res.data, "keywords") if isinstance(t, (str, int, float))][:20]
                if not terms:
                    continue
                conn.execute(
                    "UPDATE mem SET keywords = ?, enriched = 1 WHERE id = ?",
                    (" ".join([row["keywords"] or "", *terms]).strip(), row["id"]),
                )
                enriched += 1
        return {"enriched": enriched, "reason": reason}


# Global retriever instance (orchestrator imports this name).
retriever = ResearchMemoryRetriever()
