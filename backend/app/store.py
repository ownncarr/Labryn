"""SQLite persistence for Labrynn.

Replaces the module-level dicts that lost every project on restart. Uses the
stdlib sqlite3 driver — no ORM, no migration framework — because the schema is
small and this has to run embedded inside a desktop app later.

Concurrency notes:
  - WAL mode so a reader never blocks the writer (SSE streams read while the
    graph writes).
  - One connection per call: sqlite3 connections are not safe to share across
    threads, and FastAPI runs sync endpoints in a threadpool.
"""
import json
import logging
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional

from app.config import settings
from app.schemas import model as model_schema

logger = logging.getLogger("labrynn.store")

_INIT_LOCK = threading.Lock()
_INITIALISED = False

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL DEFAULT '',
    objective       TEXT NOT NULL DEFAULT '',
    status          TEXT NOT NULL DEFAULT 'draft',
    dataset_path    TEXT,
    dataset_profile TEXT,
    constraints     TEXT,
    autonomy_mode   TEXT NOT NULL DEFAULT 'supervised',
    mode            TEXT NOT NULL DEFAULT 'build',
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS runs (
    id            TEXT PRIMARY KEY,
    project_id    TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    status        TEXT NOT NULL DEFAULT 'running',
    objective     TEXT NOT NULL DEFAULT '',
    state         TEXT,
    error         TEXT,
    started_at    TEXT NOT NULL DEFAULT (datetime('now')),
    finished_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_project ON runs(project_id, started_at DESC);

CREATE TABLE IF NOT EXISTS steps (
    id          TEXT PRIMARY KEY,
    run_id      TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    project_id  TEXT NOT NULL,
    seq         INTEGER NOT NULL,
    payload     TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_steps_run ON steps(run_id, seq);

CREATE TABLE IF NOT EXISTS findings (
    id          TEXT PRIMARY KEY,
    run_id      TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    project_id  TEXT NOT NULL,
    payload     TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_findings_project ON findings(project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS hypotheses (
    id          TEXT PRIMARY KEY,
    run_id      TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    project_id  TEXT NOT NULL,
    payload     TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'untested',
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_hyp_project ON hypotheses(project_id);

-- Conversation transcript. Previously lived only in React state, so every
-- refresh or workspace switch silently discarded the whole chat.
CREATE TABLE IF NOT EXISTS messages (
    id          TEXT PRIMARY KEY,
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    role        TEXT NOT NULL,           -- 'user' | 'agent' | 'system'
    content     TEXT NOT NULL,
    step_id     TEXT,                    -- links an agent message to its step
    offered     TEXT,                    -- JSON: source candidates this reply proposed
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_msg_project ON messages(project_id, created_at);

-- Socratic framing / hypothesis challenges, so the thinking-partner history
-- survives a restart alongside the rest of the research program.
CREATE TABLE IF NOT EXISTS socratic (
    id          TEXT PRIMARY KEY,
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    -- 'framing' | 'challenge' | 'memory'. THE THIRD ONE IS NOT SOCRATIC: rows
    -- with kind='memory' hold the entire durable fact ledger (engines/memory.py,
    -- STORE_KIND). It lives here because the ledger is one append-only JSON blob
    -- per project and this table already had that shape. The comment used to
    -- name only the first two, which is how someone writes
    -- `DELETE WHERE kind NOT IN ('framing','challenge')` and deletes the second
    -- brain. `latest_socratic` filters by kind, so the kinds never collide.
    kind        TEXT NOT NULL,
    payload     TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_socratic_project ON socratic(project_id, created_at DESC);

-- Model experiments produced by a run.
CREATE TABLE IF NOT EXISTS models (
    id          TEXT PRIMARY KEY,
    run_id      TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    project_id  TEXT NOT NULL,
    payload     TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_models_project ON models(project_id);

-- Anti-hallucination gate verdicts. A claim withheld from the user is useless
-- unless the UI can say WHY it was withheld, so the verdict outlives the run.
CREATE TABLE IF NOT EXISTS gate_results (
    id          TEXT PRIMARY KEY,
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    finding_id  TEXT,
    payload     TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_gate_project ON gate_results(project_id, created_at DESC);

-- Pipelines: repeatable investigations stored as capability invocations, NOT as
-- scripts. (pipeline_id, version) is the key so a version is never overwritten:
-- "why did v2 differ from v1?" is unanswerable once v1 is gone.
CREATE TABLE IF NOT EXISTS pipelines (
    pipeline_id TEXT NOT NULL,
    version     INTEGER NOT NULL,
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name        TEXT NOT NULL DEFAULT '',
    steps       TEXT NOT NULL,
    dropped     TEXT,        -- steps promotion could not make repeatable, and why
    graph       TEXT,        -- the node graph the user designed; steps is its flattening
    config      TEXT,        -- run behaviour; absent = stateless (see pipeline_config)
    provenance  TEXT,        -- WHY it exists: the turn that asked (see engines/provenance)
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (pipeline_id, version)
);
CREATE INDEX IF NOT EXISTS idx_pipelines_project ON pipelines(project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    id          TEXT PRIMARY KEY,
    pipeline_id TEXT NOT NULL,
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    payload     TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_plruns_pipeline ON pipeline_runs(pipeline_id, created_at DESC);

CREATE TABLE IF NOT EXISTS pipeline_controls (
    run_id TEXT PRIMARY KEY,
    requested TEXT NOT NULL DEFAULT 'running',
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- THE RUN GRAPH. One run is a graph of what happened, not a chat plus a list
-- of steps: nodes for the request, the plan, each model call, each tool call,
-- each file, each dataset, each transform, each hypothesis, test, piece of
-- evidence, claim and output; edges for produced_by, used_by, derived_from,
-- supports, refutes, blocked_by and supersedes.
--
-- TWO TABLES, NOT ONE JSON COLUMN, and that is the whole point. "Where did
-- this claim come from" is a traversal, and a traversal over a blob means
-- loading every run in the project and walking it in Python. As rows it is a
-- join, and `app/engines/run_graph.py` reads them back into `graph.Graph` --
-- which already owns `reaches`, `paths` and `neighbours` -- so no traversal
-- code was written for this.
--
-- SCOPED TO THE PROJECT, KEYED BY RUN. A node is `(project_id, node_id)`
-- because lineage crosses runs: the file run 7 read is the file run 3 wrote,
-- and identifying it per-run would make that edge unexpressible. `run_id` on
-- each row is the FIRST run that observed it, which is what a per-run view
-- filters on.
--
-- A FILE NODE'S ID CARRIES ITS CONTENT HASH. Three runs writing the same path
-- produce three nodes and two `supersedes` edges, instead of one node whose
-- meaning silently changed. Runs were already versioned; their outputs were
-- not, and that asymmetry is a data-loss bug wearing a schema.
CREATE TABLE IF NOT EXISTS run_nodes (
    project_id   TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    node_id      TEXT NOT NULL,
    run_id       TEXT NOT NULL DEFAULT '',
    kind         TEXT NOT NULL,
    label        TEXT NOT NULL DEFAULT '',
    attrs        TEXT,
    first_seen   TEXT,
    observations INTEGER NOT NULL DEFAULT 1,
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (project_id, node_id)
);
CREATE INDEX IF NOT EXISTS idx_run_nodes_run ON run_nodes(run_id);
CREATE INDEX IF NOT EXISTS idx_run_nodes_kind ON run_nodes(project_id, kind, label);

CREATE TABLE IF NOT EXISTS run_edges (
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    source      TEXT NOT NULL,
    target      TEXT NOT NULL,
    kind        TEXT NOT NULL,
    run_id      TEXT NOT NULL DEFAULT '',
    -- What OBSERVED this arrow. Never empty; `graph.Graph.add_edge` refuses an
    -- edge without one before it ever reaches here.
    basis       TEXT NOT NULL,
    weight      REAL,
    directed    INTEGER NOT NULL DEFAULT 1,
    attrs       TEXT,
    caveat      TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (project_id, source, target, kind)
);
CREATE INDEX IF NOT EXISTS idx_run_edges_run ON run_edges(run_id);
CREATE INDEX IF NOT EXISTS idx_run_edges_target ON run_edges(project_id, target);
CREATE INDEX IF NOT EXISTS idx_run_edges_source ON run_edges(project_id, source);

-- Plans, which are PRE-REGISTRATIONS. The planner used to hand its plan to the
-- chat response and nothing else, so the hypotheses a run claimed to have
-- stated in advance existed only in a chat bubble the user could scroll past.
-- `payload` is written once and never updated: a pre-registration that can be
-- edited after the result is in is not one. Divergence from it is recorded in
-- the separate `divergence` column, so "what we said we would do" and "what we
-- actually did" can never be conflated into a plan that silently rewrote itself.
CREATE TABLE IF NOT EXISTS plans (
    id          TEXT PRIMARY KEY,
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    run_id      TEXT,
    payload     TEXT NOT NULL,
    divergence  TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_plans_project ON plans(project_id, created_at DESC);

-- A named, externally-addressable piece of knowledge, and the standing pipeline
-- that keeps it current. `slug` is the STABLE external name: other software
-- addresses this row by slug forever, so it is unique and never rewritten.
--
-- Every column here is a FACT. There is deliberately no `state`/`stale` column:
-- freshness is derived on read from `computed_at`, `stale_after_sec` and the
-- refresh columns, for the reason `run_ledger.py:1-14` gives for tasks — a
-- stored freshness flag is the "stale value presented as current" bug wearing a
-- schema. `last_attempt_at` and the value's `computed_at` are separate columns
-- on separate tables precisely so an ATTEMPT can never advance the timestamp of
-- the value being served.
CREATE TABLE IF NOT EXISTS signals (
    id              TEXT PRIMARY KEY,
    slug            TEXT NOT NULL UNIQUE,
    project_id      TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    pipeline_id     TEXT NOT NULL,
    name            TEXT NOT NULL DEFAULT '',
    unit            TEXT NOT NULL DEFAULT '',
    output_spec     TEXT NOT NULL,
    -- A standing refresh has no caller to hand it a file, so the input is
    -- stored. NULL means the pipeline needs no dataset.
    dataset_path    TEXT,

    enabled         INTEGER NOT NULL DEFAULT 1,
    interval_sec    INTEGER,
    stale_after_sec INTEGER NOT NULL DEFAULT 86400,
    next_due_at     TEXT,
    claimed_at      TEXT,

    last_attempt_at      TEXT,
    last_outcome         TEXT,
    last_error           TEXT,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    failing_since        TEXT,

    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_signals_due ON signals(enabled, next_due_at);
CREATE INDEX IF NOT EXISTS idx_signals_project ON signals(project_id);

-- Append-only value history, same convention as (pipeline_id, version): a row
-- is never updated except to retract it, because "why did the value change last
-- Tuesday?" is unanswerable once Monday's row is gone. Retraction is
-- supersession, not deletion — the value stays and gains a reason.
CREATE TABLE IF NOT EXISTS signal_values (
    id                TEXT PRIMARY KEY,
    signal_id         TEXT NOT NULL REFERENCES signals(id) ON DELETE CASCADE,
    version           INTEGER NOT NULL,
    value_num         REAL,
    value_text        TEXT,
    confidence        REAL,
    -- Mandatory, and one of exactly three: 'agreement' | 'interval' |
    -- 'not_computed'. A confidence with no declared basis is a number whose
    -- meaning is undefined, which is the defect this whole product is against.
    confidence_basis  TEXT NOT NULL,
    evidence_count    INTEGER NOT NULL DEFAULT 0,
    evidence          TEXT NOT NULL DEFAULT '{}',
    pipeline_run_id   TEXT,
    computed_at       TEXT NOT NULL DEFAULT (datetime('now')),
    retracted_at      TEXT,
    retraction_reason TEXT,
    UNIQUE (signal_id, version),
    CHECK (confidence_basis IN ('agreement', 'interval', 'not_computed')),
    CHECK (confidence IS NULL OR confidence_basis != 'not_computed')
);
CREATE INDEX IF NOT EXISTS idx_sigval_latest ON signal_values(signal_id, version DESC);

-- Composition edges. `upstream_slug` is NOT NULL TEXT beside a NULLABLE FK on
-- purpose: when an upstream workspace is deleted the FK goes to NULL and the
-- NAME survives, so the downstream can still say WHAT it lost. Cascading the
-- edge away instead would make the downstream read `current` the moment its
-- input ceased to exist — the worst possible outcome, and what a naive FK gives.
CREATE TABLE IF NOT EXISTS signal_inputs (
    downstream_id TEXT NOT NULL REFERENCES signals(id) ON DELETE CASCADE,
    upstream_id   TEXT REFERENCES signals(id) ON DELETE SET NULL,
    upstream_slug TEXT NOT NULL,
    -- When the upstream's workspace was deleted, so the downstream can say WHEN
    -- it lost the input and not merely that it did.
    upstream_lost_at TEXT,
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (downstream_id, upstream_slug)
);
CREATE INDEX IF NOT EXISTS idx_siginputs_up ON signal_inputs(upstream_id);

-- Claims READ FROM THE WORLD — the knowledge base behind `engines/knowledge.py`.
-- A row here is not a measurement and must never be treated as one: nothing in
-- the run produced it, a web page said it.
--
-- There is deliberately NO `is_true` column and NO `verdict` column. The
-- verdict (unchecked / corroborated / uncorroborated / contradicted / stale) is
-- DERIVED on read from the evidence below, for the same reason `signals` stores
-- no freshness flag: a stored verdict beside the evidence it summarises is the
-- pair that drifts, and the one that drifts is always the one being shown.
--
-- `sources` and `contradictions` are JSON lists of evidence objects, each
-- carrying the exact quoted span plus the page sha256 it was taken from — that
-- pair is what makes staleness DETECTABLE instead of assumed. Contradictions
-- live in their own column and are never merged into or cancelled by `sources`:
-- counting them against each other is how a majority of bad sources wins.
--
-- `last_checked_at` is NULL until something actually re-derived this claim.
-- NULL means "never checked", which is a different fact from "checked and only
-- one source has it", and the two must not collapse.
CREATE TABLE IF NOT EXISTS knowledge_claims (
    id              TEXT PRIMARY KEY,
    project_id      TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    text            TEXT NOT NULL,
    sources         TEXT NOT NULL DEFAULT '[]',
    contradictions  TEXT NOT NULL DEFAULT '[]',
    first_seen_at   TEXT NOT NULL DEFAULT (datetime('now')),
    last_checked_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_knowledge_project ON knowledge_claims(project_id, first_seen_at DESC);

-- Human judgements about individual rows: the path from an unlabelled anomaly
-- problem to a supervised one. ~50 of these and precision/recall stop being
-- unavailable and the supervised tournament can rank detectors honestly.
--
-- KEYED ON THE FILE'S CONTENT, NOT ITS PATH. `data.csv` re-uploaded with
-- different contents would otherwise inherit the previous file's labels — the
-- same class of bug `dataset_nature` uses a content hash to avoid, except here
-- the consequence is a precision number computed against judgements that were
-- made about other rows entirely.
--
-- WHY `row_index` IS ENOUGH TO NAME A ROW. A positional index is unstable
-- under re-sorting or filtering, which is normally fatal. It is not fatal here
-- for exactly one reason: the label is filed under the file's sha256, and the
-- same bytes always read back in the same order. A re-sorted file IS different
-- bytes, so it has a different sha256, so it matches no sample and inherits no
-- labels — the instability turns into a miss instead of a mislabel. A stored
-- per-row digest would be a second identity for the same row that could
-- disagree with the first, and it cannot name a duplicated row uniquely anyway.
--
-- The sample is its own row because HOW IT WAS DRAWN is a property of the
-- sample, not of any one judgement, and it is the fact that decides what the
-- labels can be used for (see SAMPLING_METHODS). Two samples over one file are
-- the normal case — a flagged batch and a random batch — and they must stay
-- separable, because merging them produces a precision number whose sampling
-- frame nobody can state.
--
-- `file_row_count` is NULLABLE and NULL means "the denominator was never
-- stated", which is not 0 and not "fully labelled". A coverage figure computed
-- against a guessed denominator is the whole failure this feature exists to
-- avoid.
CREATE TABLE IF NOT EXISTS label_samples (
    id              TEXT PRIMARY KEY,
    project_id      TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    file_sha256     TEXT NOT NULL,
    file_name       TEXT NOT NULL DEFAULT '',
    method          TEXT NOT NULL,
    method_note     TEXT NOT NULL DEFAULT '',
    file_row_count  INTEGER,
    labelled_by     TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_label_samples_file
    ON label_samples(project_id, file_sha256, created_at DESC);

-- One judgement about one row. A row NOBODY judged has NO ROW HERE, and that
-- absence is the answer: it is unlabelled, never negative. Storing an implicit
-- "normal" for the unexamined rows is the single most common way this feature
-- goes wrong, and it manufactures a precision number out of nothing.
CREATE TABLE IF NOT EXISTS labels (
    sample_id   TEXT NOT NULL REFERENCES label_samples(id) ON DELETE CASCADE,
    row_index   INTEGER NOT NULL,
    verdict     TEXT NOT NULL,
    PRIMARY KEY (sample_id, row_index)
);
"""


def db_path() -> Path:
    """Where the database lives — deliberately OUTSIDE WORKSPACE_ROOT.

    It used to sit in the sandbox's own working directory, so model-authored
    code could open `labrynn.db` by a relative name and rewrite the findings,
    plans and gate verdicts the anti-hallucination machinery treats as ground
    truth. A sibling directory is not an OS security boundary — code that
    constructs an absolute path can still reach it — but it removes the whole
    accidental class: no relative open, no `glob('*.db')`, no cwd walk from a
    sandboxed script lands on it any more.
    """
    from app.config import state_root

    return state_root() / "labrynn.db"


def migrate_out_of_workspace(legacy: Path, target: Path) -> None:
    """Move a pre-existing SQLite database out of the sandbox's reach, once.

    Silent recreation would have looked like total data loss to anyone who had
    already used the product, so the old file is moved rather than abandoned.

    THE SIDECARS ARE THE POINT, and they are why this is one function rather
    than a `shutil.move` at each call site. A SQLite database in WAL mode is
    THREE files: moving `x.db` and leaving `x.db-wal` behind loses every write
    still in the log and can leave the pair inconsistent. The checkpointer grew
    its own three-line version of this and had exactly that bug.
    """
    if target.exists() or not legacy.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        src = legacy.with_name(legacy.name + suffix)
        if src.exists():
            try:
                src.replace(target.with_name(target.name + suffix))
            except OSError as e:  # a locked file on Windows; the new DB still works
                logger.warning("could not move %s: %s", src, e)
    logger.info("Migrated %s out of the sandbox workspace to %s", legacy, target)


def _migrate_db_out_of_workspace(target: Path) -> None:
    """The store's own database. Kept as the name the store's callers use."""
    migrate_out_of_workspace(settings.WORKSPACE_ROOT / "labrynn.db", target)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """Yield a configured connection, committing on success."""
    init_db()
    conn = sqlite3.connect(db_path(), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Create the schema once per process."""
    global _INITIALISED
    if _INITIALISED:
        return
    with _INIT_LOCK:
        if _INITIALISED:
            return
        target = db_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        _migrate_db_out_of_workspace(target)
        conn = sqlite3.connect(target, timeout=15.0)
        try:
            # WAL must be set outside a transaction and persists on the file.
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.executescript(SCHEMA)
            _add_missing_columns(conn)
            conn.commit()
        finally:
            conn.close()
        _INITIALISED = True
        logger.info("SQLite store ready at %s", db_path())


#: Columns added after a table shipped. `CREATE TABLE IF NOT EXISTS` does
#: nothing to an existing table, so a new column reaches a live database only
#: through ALTER — and a user with a 5 MB database is the normal case here, not
#: the exception.
_ADDED_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("messages", "offered", "TEXT"),
    # Steps that could NOT be made repeatable when this pipeline was promoted.
    # They were dropped in silence: three agent steps went in, two came out,
    # the missing one had computed the result, and nothing in the API response,
    # the record or the run mentioned it.
    ("pipelines", "dropped", "TEXT"),
    # The node GRAPH the user designed. `steps` remains the execution
    # projection (a topological flattening of this), so pipelines saved before
    # the graph existed keep running through exactly the same executor and a
    # graph-less row is a valid row, not a broken one.
    ("pipelines", "graph", "TEXT"),
    # WHY this pipeline exists: the step that created it and, when a consent
    # gate ran, whether the user actually asked. `consent.gate` computed that
    # for every promotion and discarded it, so nothing in the store could tell
    # the pipeline a user requested from one a run built on its own initiative
    # -- the exact distinction the gate exists to draw. Tri-state on read:
    # absent means nobody recorded it, never "they did not ask".
    ("pipelines", "provenance", "TEXT"),
    # Per-pipeline run configuration: stateless vs standing, and what a run is
    # permitted to change. Absent means stateless, so adding this could not
    # give an already-saved pipeline permission it never had.
    ("pipelines", "config", "TEXT"),
    # Build mode or execute mode. Absent means BUILD, which is what every
    # existing workspace has been doing — a migration must not take a
    # permission away from a workspace that already had it.
    ("projects", "mode", "TEXT"),
    # Whether THIS answer could be verified: `measured` | `unverified` |
    # `not_attempted`, decided once by `converse.conclusion` from what the run
    # recorded. It rode only on the chat RESPONSE, so the badge died on reload
    # while the sentence survived inside `content` — the reader was told the
    # fact on the turn and never again. Absent means the turn predates the
    # field, which a client must render as no badge rather than as a verdict:
    # "nothing recorded" and "not verified" are the two facts this whole build
    # exists to keep apart.
    ("messages", "conclusion", "TEXT"),
)


def _add_missing_columns(conn: sqlite3.Connection) -> None:
    for table, column, decl in _ADDED_COLUMNS:
        existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if existing and column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
            logger.info("Added %s.%s to an existing database", table, column)


def _dumps(value: Any) -> Optional[str]:
    if value is None:
        return None
    return json.dumps(value, default=str)


def _loads(value: Optional[str]) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return None


# ---------------------------------------------------------------------------
# Projects
# ---------------------------------------------------------------------------
def upsert_project(
    project_id: str,
    *,
    name: Optional[str] = None,
    objective: Optional[str] = None,
    status: Optional[str] = None,
    dataset_path: Optional[str] = None,
    dataset_profile: Optional[dict] = None,
    constraints: Optional[dict] = None,
    autonomy_mode: Optional[str] = None,
    mode: Optional[str] = None,
) -> None:
    """Insert or partially update a project. Only non-None fields are written."""
    with connect() as conn:
        conn.execute(
            "INSERT INTO projects (id, name, objective) VALUES (?, ?, ?) "
            "ON CONFLICT(id) DO NOTHING",
            (project_id, name or project_id, objective or ""),
        )
        sets, params = [], []
        for column, value in (
            ("name", name),
            ("objective", objective),
            ("status", status),
            ("mode", mode),
            ("dataset_path", dataset_path),
            ("dataset_profile", _dumps(dataset_profile)),
            ("constraints", _dumps(constraints)),
            ("autonomy_mode", autonomy_mode),
        ):
            if value is not None:
                sets.append(f"{column} = ?")
                params.append(value)
        if sets:
            sets.append("updated_at = datetime('now')")
            params.append(project_id)
            conn.execute(f"UPDATE projects SET {', '.join(sets)} WHERE id = ?", params)


def _project_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "objective": row["objective"],
        "status": row["status"],
        "datasetPath": row["dataset_path"],
        "datasetProfile": _loads(row["dataset_profile"]),
        "constraints": _loads(row["constraints"]),
        "autonomyMode": row["autonomy_mode"],
        # Guarded on the KEYS, not on a try/except. This mapper is an explicit
        # allow-list, so a column added by migration is invisible until it is
        # named here — the write landed and the read dropped it, and the mode
        # simply did not persist as far as any caller could tell. And on a
        # database the migration has not reached yet, `row["mode"]` raises
        # rather than returning None.
        "mode": (row["mode"] if "mode" in row.keys() else ""),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def list_projects() -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM projects ORDER BY updated_at DESC"
        ).fetchall()
    return [_project_row_to_dict(r) for r in rows]


def get_project(project_id: str) -> Optional[dict[str, Any]]:
    with connect() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    return _project_row_to_dict(row) if row else None


def delete_project(project_id: str) -> bool:
    """Delete a project's rows AND its workspace directory.

    The UI promises the user that everything "will be permanently removed". The
    project-scoped tables cascade (a count used to stand here; it went stale the
    first time a table was added), but WORKSPACE_ROOT/<project_id> — the scripts, CSVs
    and outputs the agent wrote — survived, so a deleted project left its data
    on disk and a re-created project with the same id would have inherited it.

    The directory is resolved through `safe_project_id`, never by string
    concatenation: an id like "../.." would otherwise aim rmtree at the whole
    workspace root. An id that cannot be one path segment has no directory to
    delete, so the row deletion still stands and nothing on disk is touched.
    """
    import shutil

    from app.engines.workspace_tools import WorkspacePathError, safe_project_id

    with connect() as conn:
        # Before the cascade: tell every signal in ANOTHER workspace what it is
        # about to lose. The edge survives (upstream_id is SET NULL beside a NOT
        # NULL slug) so the downstream can name the missing input either way;
        # this is what turns an unexplained `input_retracted` into a reason.
        try:
            from app.engines.signals import note_project_deletion

            note_project_deletion(conn, project_id)
        except Exception as e:  # a delete must not fail on its own bookkeeping
            logger.warning("could not record signal retractions for %s: %s", project_id, e)
        cur = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    deleted = cur.rowcount > 0
    if not deleted:
        return False

    # The credential vault is a SIBLING of the workspace root, so the rmtree
    # below cannot reach it. Without this line a user who deletes a workspace
    # keeps its API keys on disk — a key they believe they revoked, which is
    # worse than one they know is live. Done before the directory removal so a
    # disk error on the workspace cannot skip it.
    try:
        from app.engines import credentials

        destroyed = credentials.delete_all(project_id)
        if destroyed:
            logger.info("destroyed %d credential(s) with project %s", destroyed, project_id)
    except WorkspacePathError:
        # An id that cannot be one path segment has no vault, exactly as it has
        # no workspace directory — the same reasoning the block below applies.
        # Treating an unusable id as a FAILED deletion would make
        # `delete_project('../..')` raise instead of safely deleting the row
        # and touching nothing, which is what the containment test asserts.
        logger.warning("Project %r has no valid credential vault path", project_id)
    except Exception as e:
        # A REAL failure — a permission error on an existing vault — is loud and
        # NOT swallowed into a success: reporting a deletion that left keys on
        # disk is the exact failure this guards.
        logger.error("could not destroy credentials for %s: %s", project_id, e)
        raise

    try:
        target = (settings.WORKSPACE_ROOT / safe_project_id(project_id)).resolve()
    except WorkspacePathError:
        logger.warning("Project %r has no valid workspace path; nothing removed from disk", project_id)
        return True

    # resolve() above follows symlinks, so re-check containment before deleting.
    if target.parent != settings.WORKSPACE_ROOT.resolve() or not target.is_dir():
        return True
    try:
        shutil.rmtree(target)
    except OSError as e:
        # The rows are gone either way; say so rather than pretending the disk
        # is clean. A locked file on Windows is the usual cause.
        logger.warning("Deleted project %s but could not remove %s: %s", project_id, target, e)
    return True


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------
def create_run(run_id: str, project_id: str, objective: str) -> None:
    """Open a run row, refusing to steal an id another project already holds.

    `scoped_model_id` fixed the SYMPTOM of the colliding-run-id bug and left the
    mechanism intact: `runs.id` is a global PRIMARY KEY, this wrote it with
    INSERT OR REPLACE, and `models.run_id` cascades. SQLite's REPLACE deletes
    the old row before inserting, which fired the cascade — so project B opening
    a run with project A's id still destroyed A's model rows and repointed A's
    run at B, exactly the outcome the fix was supposed to have removed:

        A models:            ['projA:runX-exp-01']
        (B calls create_run("runX", "projB"))
        A models after B:    []

    DO NOTHING instead of REPLACE, and a cross-project id is an error rather
    than a silent takeover. Re-opening a run in its OWN project is a no-op, so
    the `_persist_models` retry path still works.

    AND IT OPENS THE PROJECT ROW ITSELF, which is the fix for a measured,
    complete loss of the durable record. `runs.project_id` is a foreign key, so
    this function raised `IntegrityError: FOREIGN KEY constraint failed` for
    any caller that had not already run `upsert_project` -- and only
    `app/api` ever had. Measured at `b11a806`:

        store.create_run('r1', 'ghost-project', 'obj')
        -> IntegrityError: FOREIGN KEY constraint failed

    Every script that drives `AgentLoop` directly creates a workspace
    directory for its project and no row, so eleven field runs produced zero
    rows in `runs`, `steps`, `findings`, `hypotheses` and `mem`. The diagnosis
    on file was "the caller forgot"; the measurement says the caller COULD NOT.
    A run is being opened against this project, the workspace for it exists on
    disk, and refusing to file it does not protect anything -- it only decides
    that the work is unrecorded.

    `upsert_project` with no fields is INSERT ... ON CONFLICT DO NOTHING, so an
    existing project is untouched, its name is never rewritten, and the
    cross-project guard below still runs unchanged.
    """
    upsert_project(project_id)
    with connect() as conn:
        conn.execute(
            "INSERT INTO runs (id, project_id, objective, status) "
            "VALUES (?, ?, ?, 'running') ON CONFLICT(id) DO NOTHING",
            (run_id, project_id, objective),
        )
        owner = conn.execute("SELECT project_id FROM runs WHERE id = ?", (run_id,)).fetchone()
    if owner and owner["project_id"] != project_id:
        raise ValueError(
            f"run id {run_id!r} already belongs to project {owner['project_id']!r}; "
            f"reusing it for {project_id!r} would destroy that project's models"
        )


def finish_run(run_id: str, status: str = "complete", error: Optional[str] = None) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE runs SET status = ?, error = ?, finished_at = datetime('now') WHERE id = ?",
            (status, error, run_id),
        )


def save_run_state(run_id: str, state: dict[str, Any]) -> None:
    plan_id = state.get("planId") or state.get("plan_id")
    with connect() as conn:
        conn.execute("UPDATE runs SET state = ? WHERE id = ?", (_dumps(state), run_id))
        # Close the plan -> run link here, where both ids are in hand.
        # `save_plan` is called at CHAT time, before any run exists, so it always
        # wrote run_id NULL, and executing the plan only ever wrote `divergence`.
        # The server therefore could not say which plans had been run, and the
        # UI carried a client-side "handled" list to compensate. Only fills a
        # NULL: a plan is executed once, and the first run that executed it is
        # the answer.
        if plan_id:
            conn.execute(
                "UPDATE plans SET run_id = ? WHERE id = ? AND run_id IS NULL",
                (run_id, str(plan_id)),
            )


def _run_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "projectId": row["project_id"],
        "status": row["status"],
        "objective": row["objective"],
        "state": _loads(row["state"]),
        "error": row["error"],
        "startedAt": row["started_at"],
        "finishedAt": row["finished_at"],
    }


def latest_run(project_id: str) -> Optional[dict[str, Any]]:
    """The project's most recent INVESTIGATION run.

    A pipeline replay opens a run row too (its trained models need one to hang
    off), but it carries no agent state, so letting one become "the latest run"
    would blank the project view every time a saved pipeline was re-run.
    `project_runs` still lists them.
    """
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM runs WHERE project_id = ? AND id NOT LIKE 'plrun-%' "
            "ORDER BY started_at DESC LIMIT 1",
            (project_id,),
        ).fetchone()
    return _run_row(row) if row else None


def get_run(run_id: str) -> Optional[dict[str, Any]]:
    """One run by its workflow id."""
    with connect() as conn:
        row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    return _run_row(row) if row else None


def project_runs(project_id: str, limit: int = 50) -> list[dict[str, Any]]:
    """Every workflow for this project, newest first."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM runs WHERE project_id = ? ORDER BY started_at DESC, rowid DESC "
            "LIMIT ?",
            (project_id, limit),
        ).fetchall()
    return [_run_row(r) for r in rows]


def run_steps(run_id: str) -> list[dict[str, Any]]:
    """Steps for ONE run, in execution order.

    `project_steps` orders by `seq` across every run in the project, and `seq`
    restarts at 0 for each run — so a project with three runs replays its
    history interleaved. Anything reasoning about a single workflow must scope
    to that workflow.
    """
    if read_jsonl():
        pid = _project_of_run(run_id)
        if pid:
            from app.engines import run_log
            # File ORDER is execution order: `seq` in the transcript is assigned
            # at append time, so the records are already in the order they
            # happened. Re-sorting on the step's own `seq` would reintroduce the
            # interleaving this function's docstring exists to prevent.
            return [r["body"] for r in run_log.records_of_type(pid, run_id, "step")]
    with connect() as conn:
        rows = conn.execute(
            "SELECT payload FROM steps WHERE run_id = ? ORDER BY seq, rowid", (run_id,)
        ).fetchall()
    return [_loads(r["payload"]) for r in rows if r["payload"]]


# ---------------------------------------------------------------------------
# The JSONL mirror — Phase 3 of the SQLite->JSONL migration
# ---------------------------------------------------------------------------
#: Off by default. Dual-write is a phase, not a feature: it exists so the
#: encoding problems (datetimes, NULL vs absent, the JSON columns already
#: stored as text) surface while NOTHING depends on the answer. Turning it on
#: is a decision, and leaving it on by accident is how a half-migrated
#: workspace ends up on a user's disk.
MIRROR_TO_JSONL = os.getenv("LABRYNN_MIRROR_JSONL", "").strip().lower() in (
    "1", "true", "yes", "on")

#: Records that belong to a PROJECT rather than to any one run. `messages` is
#: the chat log and `socratic` is a per-project journal; neither has a run to
#: file under, and inventing one would make the transcript lie about what
#: produced it. A reserved stream is honest: it is plainly not a run id.
PROJECT_STREAM = "_project"

#: Phase 5: read from the transcripts instead of SQLite. Writes still go to
#: BOTH, which is what makes this the last reversible point — if a read path is
#: wrong, clear the flag and no data has been lost.
#:
#: Separate from `MIRROR_TO_JSONL` on purpose. Reading JSONL without mirroring
#: to it is incoherent, so `read_jsonl()` requires both rather than letting a
#: half-set environment serve empty results as though the workspace were empty.
READ_FROM_JSONL = os.getenv("LABRYNN_READ_JSONL", "").strip().lower() in (
    "1", "true", "yes", "on")


def read_jsonl() -> bool:
    """Whether reads should come from the transcripts.

    Both flags, always. A process reading JSONL that never wrote any would
    report every workspace as empty — which is indistinguishable, to a user,
    from having lost their work.
    """
    return READ_FROM_JSONL and MIRROR_TO_JSONL


def _project_records(project_id: str, type: str) -> list[dict[str, Any]]:
    """Every record of one type across ALL of a project's streams.

    A project's steps live in one transcript per run plus the `_project`
    stream, so a project-scoped read is a gather rather than a single file.
    Bounded to one project's directory — the listing path, which is the one
    with a measured incident behind it, still reads `index.json` and never
    comes through here.
    """
    from app.engines import run_log

    out: list[dict[str, Any]] = []
    for entry in run_log.runs(project_id):
        out.extend(r["body"] for r in run_log.records_of_type(
            project_id, entry["run"], type))
    return out


def _project_of_run(run_id: str) -> Optional[str]:
    """Which project owns a run.

    The transcripts are keyed by project and `run_steps` is given only a run
    id, so the mapping has to come from somewhere. It comes from `runs`, which
    is NOT on the move list and stays in SQLite — the index that makes the
    file layout addressable.
    """
    with connect() as conn:
        row = conn.execute("SELECT project_id FROM runs WHERE id = ?", (run_id,)).fetchone()
    return row["project_id"] if row else None


def _mirror(project_id: str, run_id: str, type: str, body: Any,
            parent: Optional[str] = None, source: Optional[str] = None) -> None:
    """Append one record to the JSONL mirror. NEVER raises.

    SQLite is authoritative for the whole of Phase 3, so a mirror failure must
    cost the mirror and nothing else. A dual-write that can take down the
    authoritative write is strictly worse than not dual-writing: it adds a way
    to lose data to a migration whose entire purpose is not losing data.
    """
    if not MIRROR_TO_JSONL:
        return
    try:
        from app.engines import run_log

        run_log.append(project_id, run_id or PROJECT_STREAM, type, body,
                       parent=parent, source=source)
    except Exception as e:  # pragma: no cover - defensive by design
        logger.warning("JSONL mirror failed for %s/%s %s: %s",
                       project_id, run_id, type, e)


# ---------------------------------------------------------------------------
# Steps / findings / hypotheses
# ---------------------------------------------------------------------------
def append_step(run_id: str, project_id: str, seq: int, step: dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO steps (id, run_id, project_id, seq, payload) VALUES (?, ?, ?, ?, ?)",
            (step.get("id") or f"{run_id}-{seq}", run_id, project_id, seq, _dumps(step)),
        )
    _mirror(project_id, run_id, "step", step,
            source=step.get("id") or f"{run_id}-{seq}")


def save_finding(run_id: str, project_id: str, finding: dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO findings (id, run_id, project_id, payload) VALUES (?, ?, ?, ?)",
            (finding.get("id"), run_id, project_id, _dumps(finding)),
        )
    _mirror(project_id, run_id, "finding", finding, source=finding.get("id"))


def save_hypotheses(run_id: str, project_id: str, hypotheses: list[dict[str, Any]]) -> None:
    with connect() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO hypotheses (id, run_id, project_id, payload, status) "
            "VALUES (?, ?, ?, ?, ?)",
            [
                (h.get("id"), run_id, project_id, _dumps(h), h.get("status", "untested"))
                for h in hypotheses
                if h.get("id")
            ],
        )
    for h in hypotheses:
        if h.get("id"):
            _mirror(project_id, run_id, "hypothesis", h, source=h.get("id"))


def project_steps(project_id: str) -> list[dict[str, Any]]:
    if read_jsonl():
        # Sorted by the STEP's `seq`, not by file order, because that is what
        # SQLite does here — and `seq` restarts at 0 for each run, so this
        # interleaves a multi-run project's history. That is pre-existing
        # behaviour (`run_steps` documents it as the reason it exists), and
        # parity means reproducing it rather than quietly improving it.
        return sorted(_project_records(project_id, "step"),
                      key=lambda b: b.get("seq", 0) if isinstance(b, dict) else 0)
    with connect() as conn:
        rows = conn.execute(
            "SELECT payload FROM steps WHERE project_id = ? ORDER BY seq", (project_id,)
        ).fetchall()
    return [_loads(r["payload"]) for r in rows if r["payload"]]


def run_output_counts(project_id: str) -> dict[str, dict[str, int]]:
    """How many steps and findings each run of this project actually filed.

    THE TABLES, which is where a step and a finding actually live. The run list
    used to count `run["state"]["steps"]`, and `runs.state` has two writers with
    two meanings: `run_graph.record_result` saves the per-run COUNTERS while
    `api/workflows` saves the whole result. Measured over 291 live runs, the
    counter form is what 137 of 143 rows hold — so the list reported **0 steps
    for 285 of 291 runs, 280 of which have steps.** The product told the user
    almost every run it had ever done produced nothing.

    Counted in SQL rather than by loading payloads: this answers "how many",
    and `run_steps` on a long run deserializes megabytes to answer it.
    """
    out: dict[str, dict[str, int]] = {}
    with connect() as conn:
        for table in ("steps", "findings"):
            # `table` is a literal from the tuple above, never input.
            for row in conn.execute(
                "SELECT run_id, COUNT(*) AS n FROM %s "
                "WHERE project_id = ? GROUP BY run_id" % table, (project_id,)
            ).fetchall():
                out.setdefault(row["run_id"], {})[table] = row["n"]
    if read_jsonl():
        # Parity, not improvement. `project_findings` has no JSONL branch, so
        # findings are SQLite in both modes and the query above is already
        # right for them; only steps have a mirror, and it has no GROUP BY.
        for run in project_runs(project_id):
            out.setdefault(run["id"], {})["steps"] = len(run_steps(run["id"]))
    return out


def is_admissible_step(step: Any) -> bool:
    """Whether ONE persisted step's output may be treated as MEASURED.

    The rule itself, defined once; `admissible_steps` is this over a sequence.
    See that function for why it lives here and what it is defending.
    """
    if not isinstance(step, dict):
        return False
    if step.get("groundingKind"):
        return True
    # LOGGED, NOT SILENT -- the cost `projects._ledger_from_steps` already
    # priced and accepted. Steps persisted before this field existed carry no
    # provenance and are therefore denied, which is the right default, but it
    # means a project with older history quietly stops grounding answers it used
    # to ground. Silent would make that unexplainable, so the two cases are told
    # apart: a MISSING key is legacy history, a key present and empty is the
    # guard doing its job on a refused measurement.
    logger.debug(
        "Step %s not admissible: %s.",
        step.get("id"),
        "no groundingKind field (persisted before provenance was recorded)"
        if "groundingKind" not in step else
        "provenance was refused or never granted",
    )
    return False


def admissible_steps(steps: Optional[Iterable[Any]]) -> Iterator[dict[str, Any]]:
    """The persisted steps whose output a reader may treat as MEASURED.

    DENY BY DEFAULT. A step only counts if whoever ran it recorded what kind of
    evidence its output is. This predicate lives HERE, next to the rows it
    describes, because three separate readers need it and each one that grew its
    own copy grew its own hole: `projects._ledger_from_steps` and
    `projects._has_measured_evidence` checked `groundingKind`, and
    `artifacts.from_steps` -- the reader whose output the user actually sees in
    a chat reply, stamped `"measured": true` -- did not.

    The hole is not theoretical. `agent_loop._ground_sandbox_result` returns no
    kind when the harness cannot independently re-derive a script's figure, and
    the `<<<LABRYNN_RESULT>>>` block STAYS in the step's stdout; `run_state`
    records that the refusal "goes to `history` and deliberately never to
    `step.observation`, so a later reader looking only at the step sees a
    successful grounding-tool call". Any reader of a step row is that reader, so
    there is one predicate and every reader routes through it.
    """
    return (s for s in (steps or []) if is_admissible_step(s))


#: Where a persisted step records the files THE RUN AUTHORED ITSELF, as
#: workspace-relative paths. It sits inside `agentAction` -- which is
#: `Step.to_dict()`, a free dict -- rather than at the top of the record,
#: because `projects.py` validates every step row against `InvestigationStep`
#: and DROPS the ones that fail. A new top-level key would be a schema change
#: with a silent discard as its failure mode.
AUTHORED_KEY = "authored"


def authored_by_earlier_runs(project_id: str) -> set[str]:
    """Workspace-relative files THIS PROJECT's runs wrote for themselves.

    WHY THIS EXISTS. `RunState.model_written` -- "every file this run authored"
    -- is an in-memory set on a loop that `api/workflows.py` constructs ONE PER
    RUN. The workspace is per PROJECT and outlives it. So run 2 in a project
    started with an empty authorship record while run 1's invented CSV was still
    sitting on disk: `_authored_by_the_model` returned False, `_provenance`
    admitted, and a figure read off a file the model made up grounded the
    answer. MEASURED, this repo, before the fix: run 1 `_authored_by_the_model
    ('data/invented.csv')` True, run 2 on the same project False, file present.
    Not a restart-only defect -- live on every multi-run project.

    NOT A SECOND AUTHORSHIP RULE, which is the point. The rule stays where it
    is (`agent_loop._record_authorship` for what a tool declares,
    `_note_model_writes` for what the mtime diff catches); this reads back the
    answer THOSE produced, stamped onto each step as the run went. A predicate
    here that re-derived authorship from tool names would be a second opinion
    that drifts -- and it would also be WRONG, because a subagent's writes reach
    `model_written` and provably reach no step's `produced`
    (`test_a_subagents_file_is_the_models_file.py` asserts `delegate_steps[0]
    .produced == []`).

    DENY NOTHING IT CANNOT NAME. A project with no steps, or with steps
    persisted before authorship was recorded, returns an empty set -- every file
    in it stays groundable. Over-denying would refuse honest work on every
    project that has ever run twice, which is a real cost and not a safe
    default; the guard against the other direction is that this is the only
    source, so a file nobody stamped is reported as unknown by the caller rather
    than as the user's.
    """
    out: set[str] = set()
    for step in project_steps(project_id):
        if not isinstance(step, dict):
            continue
        action = step.get("agentAction")
        if not isinstance(action, dict):
            continue
        for path in action.get(AUTHORED_KEY) or ():
            if isinstance(path, str) and path:
                out.add(path)
    return out


def authored_file_provenance(project_id: str) -> dict[str, dict[str, str]]:
    """The latest run that recorded authorship of each workspace-relative file."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT s.run_id, s.payload, COALESCE(r.finished_at, s.created_at) AS written "
            "FROM steps s JOIN runs r ON r.id = s.run_id "
            "WHERE s.project_id = ? ORDER BY s.rowid",
            (project_id,),
        ).fetchall()
    out: dict[str, dict[str, str]] = {}
    for row in rows:
        step = _loads(row["payload"])
        action = step.get("agentAction") if isinstance(step, dict) else None
        if not isinstance(action, dict):
            continue
        for path in action.get(AUTHORED_KEY) or ():
            if isinstance(path, str) and path:
                out[path] = {"run": row["run_id"], "written": row["written"]}
    return out


def grounding_kind_of(step: Any) -> Optional[str]:
    """What kind of evidence this step's output may be cited as, if any.

    READ, not re-derived. The loop already decided this per step -- including
    the cases a tool-name table cannot express: `run_python` was removed from
    `_GROUNDING_TOOLS` because running a script is not by itself a measurement,
    and the loop instead sets `grounding_kind` on the steps whose result it
    INDEPENDENTLY VERIFIED against the raw file. Recomputing from the table here
    threw that away, so a verified result was persisted with `groundingKind:
    null` and could never ground a chat answer.

    Two derivations of one fact is the pattern that produced two disagreeing
    redactors on two routers. The fallback below is only for a step shape that
    carries no decision at all (the deterministic graph's).

    MOVED HERE FROM `api/workflows.py` by BUILDER-E1, unchanged, with the row
    shape it feeds -- see `agent_step_record`. `api.workflows._grounding_kind_of`
    is now a name for this function.
    """
    if not getattr(step, "ok", False):
        return None
    decided = getattr(step, "grounding_kind", None)
    if decided:
        return decided.value if hasattr(decided, "value") else str(decided)
    from app.engines.agent_loop import _GROUNDING_TOOLS

    kind = _GROUNDING_TOOLS.get(getattr(step, "tool", ""))
    return kind.value if kind else None


def authored_since(project_id: str, agent: Any, already: set[str]) -> list[str]:
    """Files THIS STEP added to the run's authorship record, workspace-relative.

    THE DELTA, not the whole set: `model_written` only grows, so the union of
    the deltas is the set, and stamping the full set on every step would copy a
    run's whole file list into every row it writes.

    Workspace-RELATIVE, because the absolute spelling is `WORKSPACE_ROOT` plus
    the project id, and persisting that would tie a provenance record to a
    directory layout that moves between a dev box, a container and a restore.
    `workflows._seed_prior_authorship` resolves it back the same way
    `_authored_by_the_model` does.

    Best effort, and deliberately so: a loop that cannot report (a test double,
    a subclass built without `__init__`) costs the step its stamp, not the run.

    MOVED HERE FROM `api/workflows.py` by BUILDER-E1, unchanged.
    """
    try:
        fresh = set(agent.state.model_written) - already
    except Exception:  # pragma: no cover - a loop with no state to report
        return []
    if not fresh:
        return []
    already |= fresh
    from app.engines import workspace_tools as wt

    return sorted(wt.relative_in_project(project_id, p) for p in fresh)


#: Where a loop keeps the paths it has already stamped onto one of its own
#: rows, when the caller did not bring its own set. See `agent_step_record`.
_STAMPED_ATTR = "_labrynn_authored_stamped"

#: Where ONE step keeps the row built from it. See `agent_step_record`.
_ROW_ATTR = "_labrynn_row"


def agent_step_record(
    run_id: str, step: Any, project_id: str,
    agent: Any = None, already: Optional[set[str]] = None,
) -> dict[str, Any]:
    """ONE agent step, shaped like an InvestigationStep, for `append_step`.

    `projects.py` validates persisted steps against InvestigationStep and DROPS
    anything that fails, so persisting the loop's own step shape would write
    rows the project endpoint then silently discards.

    WHY IT LIVES IN THE STORE AND NOT IN THE API, which is the only thing
    BUILDER-E1 changed about it. `store.append_step` was called from
    `api/workflows.py` and from nowhere else, so a run driven straight through
    `AgentLoop` -- every benchmark script, every field task, every direct
    caller -- persisted NO steps at all: measured at 16 `steps` rows across 4
    runs of 96 in the live store, and 0 of 89 runs holding an observation
    anywhere durable. The row shape sitting in the API layer is what made that
    hard to fix, because an engine must not import `app.api.workflows` (it
    pulls FastAPI and half the engines in behind it, inside a hot loop). So the
    SHAPE moves down here next to the WRITER, one definition, and
    `api.workflows._loop_step_record` is now a name for this function.

    `already` IS THE RUN'S MEMORY, NOT THE STEP'S. A caller that owns the run
    (the API route) passes its own set. A caller that does not -- the loop
    itself -- passes none, and the set is kept on the agent object, which is
    built once per run and is therefore exactly the right lifetime. An object
    that will not hold an attribute (a slotted test double) costs the run its
    delta compression and nothing else: every stamp is then the full set.

    ONE ROW PER STEP, BUILT ONCE, and this is what makes it safe for two
    callers to ask for the same step's row. `authored_since` is a DELTA against
    a growing set, so the first caller to build a step's row consumes that
    step's new paths and an independent second build of the same step would
    come back with `authored: []` -- the streamed copy and the persisted copy
    disagreeing about provenance, decided by call order. Memoised on the step
    itself, so both callers get the identical dict (and the identical
    timestamp), whichever asks first. A step that will not hold an attribute
    falls back to building twice, which is what happens today.
    """
    import datetime

    cached = getattr(step, _ROW_ATTR, None)
    if isinstance(cached, dict):
        return cached
    if already is None:
        already = getattr(agent, _STAMPED_ATTR, None)
        if already is None:
            already = set()
            try:
                setattr(agent, _STAMPED_ATTR, already)
            except Exception:  # pragma: no cover - a slotted or frozen double
                pass
    record = {
        "id": f"{run_id}-agent-{step.index}",
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "type": "EXECUTION" if step.ok else "OBSERVATION",
        "title": f"{step.tool}" + ("" if step.ok else " (failed)"),
        "description": step.thought,
        "codeSnippet": step.args.get("code") or step.args.get("content"),
        "stdout": step.observation,
        # Carry the loop's own provenance decision through persistence. The loop
        # gates its in-run ledger on `_GROUNDING_TOOLS` — a file read moves bytes,
        # it does not measure — but that ruling was lost on the way to SQLite, so
        # a later reader admitted read_file output as evidence and a figure the
        # model wrote into a file could ground itself.
        "groundingKind": grounding_kind_of(step),
        "durationSec": step.duration_sec,
        # The raw decision, for anything that wants the tool arguments back —
        # plus WHO WROTE WHAT, which is the same kind of carry as `groundingKind`
        # above and exists for the same reason. The loop's authorship record is
        # an in-memory set on an object built once per run, so a file run 1's
        # script invented came back clean in run 2. Present even when empty:
        # `is_admissible_step` already turns on the difference between a key
        # that is missing (legacy history) and one that is present and says
        # nothing, and this record needs that distinction for the same reason.
        "agentAction": {
            **step.to_dict(),
            AUTHORED_KEY: authored_since(project_id, agent, already),
        },
    }
    try:
        setattr(step, _ROW_ATTR, record)
    except Exception:  # pragma: no cover - a slotted or frozen step
        pass
    return record


def steps_that_wrote_data(
    project_ids: Optional[list[str]] = None,
    *,
    tools: Optional[tuple[str, ...]] = None,
    result_keys: Optional[tuple[str, ...]] = None,
) -> list[dict[str, Any]]:
    """Every recorded step that named a data file it WROTE.

    This is how "Labrynn produced this dataset" is answered, and it is answered
    from a recorded fact rather than from a filename convention: `write_file`
    stores the path it was given in `agentAction.args.path`, and
    `data_transform` returns `outputPath` (data_engine.py:707), which lands in
    the step's stdout. A file in `data/` that appears in neither, and has no
    fetch provenance, was put there by the user.

    Filtered in SQL rather than by reading every payload. `steps_for_projects`
    exists for the case where the caller wants them all, and its own docstring
    records what pulling everything cost: 66,944 ms across 1,698 queries on a
    738-project install. The home screen is the FIRST call the UI makes, so
    this one narrows before it deserialises — the two `LIKE` clauses are the
    only two shapes a write can take, and `test_resources.py` fails if a third
    is ever added without coming through here.
    """
    # Built from the caller's own lists rather than restated here. They were
    # two enumerations of "which steps write a file": this narrowing clause,
    # and the tool check in `resources._written`. A tool added to one and not
    # the other does not error — the step never arrives, and its output is
    # silently reclassified as something the user uploaded, which is a failure
    # with no symptom.
    names = tuple(tools or ())
    keys = tuple(result_keys or ())
    if not names and not keys:
        return []
    clauses = [f"payload LIKE '%\"{n}\"%'" for n in names]
    clauses += [f"payload LIKE '%{k}%'" for k in keys]
    where = "(" + " OR ".join(clauses) + ")"
    with connect() as conn:
        if project_ids:
            rows = []
            for chunk in _chunked(list(project_ids)):
                marks = ",".join("?" * len(chunk))
                rows.extend(
                    conn.execute(
                        f"SELECT project_id, run_id, payload, created_at FROM steps"
                        f" WHERE project_id IN ({marks}) AND {where}"
                        " ORDER BY project_id, seq",
                        chunk,
                    ).fetchall()
                )
        else:
            rows = conn.execute(
                f"SELECT project_id, run_id, payload, created_at FROM steps"
                f" WHERE {where} ORDER BY project_id, seq"
            ).fetchall()

    out: list[dict[str, Any]] = []
    for r in rows:
        try:
            payload = json.loads(r["payload"])
        except (ValueError, TypeError):
            # A payload we cannot parse is not evidence of anything. Skipping it
            # under-claims, which is the right direction: the file falls back to
            # "uploaded", and nothing is asserted about an origin nobody read.
            continue
        out.append({
            "projectId": r["project_id"],
            "runId": r["run_id"],
            "createdAt": r["created_at"],
            "payload": payload,
        })
    return out


def project_findings(
    project_id: str, *, include_retracted: bool = False
) -> list[dict[str, Any]]:
    """Findings for a project, WITHOUT the ones the user has refuted.

    `memory.retracted()` was implemented, dated and attributed, and applied on
    exactly one path — the chat route. Every other reader came through here, so
    `GET /projects/{id}`, `/research-state`, `/workflows/{id}/state` and the
    retriever kept serving a finding the user had explicitly disproved, at its
    original 0.99 confidence. `save_finding` has no update or retract path by
    design (the refutation is a separate, dated statement rather than an edit
    that erases what was claimed), which makes the READ the only place the rule
    can be enforced — and enforcing it in the shared reader is the only way the
    next caller inherits it instead of re-introducing the hole.

    `include_retracted=True` returns everything, for the one caller that needs
    the refuted set on purpose: `api/projects.py`'s chat context builder, which
    splits findings into "ESTABLISHED" and "FINDINGS THE USER HAS REFUTED" and
    must keep showing the second block. That call site needs the keyword —
    without it the refuted block renders empty
    (`test_second_brain.py::test_a_refuted_finding_stops_being_offered_as_measured`).
    """
    with connect() as conn:
        rows = conn.execute(
            "SELECT payload FROM findings WHERE project_id = ? ORDER BY created_at", (project_id,)
        ).fetchall()
    findings = [_loads(r["payload"]) for r in rows if r["payload"]]
    if include_retracted:
        return findings
    gone = retracted_finding_ids(project_id)          # once, not once per row
    if not gone:
        return findings
    return [f for f in findings
            if not isinstance(f, dict) or f.get("id") not in gone]


#: SQLite's default host-parameter ceiling is 999. Chunking below it keeps this
#: correct on an old build without needing to ask which one is loaded.
_IN_CHUNK = 900


def _chunked(ids: list[str]):
    for i in range(0, len(ids), _IN_CHUNK):
        yield ids[i:i + _IN_CHUNK]


def latest_socratic_many(
    project_ids: list[str], kind: str
) -> dict[str, dict[str, Any]]:
    """`latest_socratic` for many projects, batched — same row, one query.

    THE SECOND HALF OF THE SAME DEFECT `steps_for_projects` fixed. That one
    batched the steps and findings; the retraction filter underneath
    `findings_for_projects` then went right on calling `memory.load` — and so
    `latest_socratic` — once per project. MEASURED on this install: 196 calls,
    4.1 s, to filter 199 findings, on the endpoint the UI opens with.

    ORDERED ASCENDING AND THE LAST ROW WINS, which is the same row
    `latest_socratic` returns with `ORDER BY created_at DESC, rowid DESC
    LIMIT 1`. The rowid tiebreak is carried deliberately: two rows written in
    the same second are ordered by insertion, and dropping that is how "the
    latest" and "the sequence" come to disagree.
    """
    out: dict[str, dict[str, Any]] = {}
    if not project_ids:
        return out
    # The JSONL reader derives "the latest" from the journal, and a second
    # implementation here would be the drift this codebase keeps paying for.
    # One call each is slower and correct; the batch below is the SQLite path.
    if read_jsonl():
        for pid in project_ids:
            payload = latest_socratic(pid, kind)
            if payload:
                out[pid] = payload
        return out
    with connect() as conn:
        for chunk in _chunked(list(project_ids)):
            marks = ",".join("?" * len(chunk))
            rows = conn.execute(
                f"SELECT project_id, payload FROM socratic WHERE kind = ? "
                f"AND project_id IN ({marks}) ORDER BY created_at ASC, rowid ASC",
                (kind, *chunk),
            ).fetchall()
            for r in rows:
                if r["payload"]:
                    out[r["project_id"]] = _loads(r["payload"])
    return out


def steps_for_projects(project_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    """Steps for many projects in ONE query each chunk, keyed by project.

    `GET /api/projects` called `project_steps` and `project_findings` once per
    project — measured at 66,944 ms across 1,698 queries on a 738-project
    install, which is the UI's FIRST call and was widely mistaken for redaction
    cost (that is ~1 s of the same request and produces byte-identical output).
    The payload shape is unchanged: the frontend reads `activeProject.steps`, so
    dropping them would be a contract change, and batching is not.
    """
    out: dict[str, list[dict[str, Any]]] = {pid: [] for pid in project_ids}
    if not project_ids:
        return out
    with connect() as conn:
        for chunk in _chunked(list(project_ids)):
            marks = ",".join("?" * len(chunk))
            rows = conn.execute(
                f"SELECT project_id, payload FROM steps WHERE project_id IN ({marks})"
                " ORDER BY project_id, seq",
                chunk,
            ).fetchall()
            for r in rows:
                if r["payload"]:
                    out.setdefault(r["project_id"], []).append(_loads(r["payload"]))
    return out


def findings_for_projects(
    project_ids: list[str], *, include_retracted: bool = False
) -> dict[str, list[dict[str, Any]]]:
    """Findings for many projects, retraction applied — the same rule as the
    single-project reader, because a second copy of that rule is exactly how the
    refuted finding survived on every path but one."""
    out: dict[str, list[dict[str, Any]]] = {pid: [] for pid in project_ids}
    if not project_ids:
        return out
    with connect() as conn:
        for chunk in _chunked(list(project_ids)):
            marks = ",".join("?" * len(chunk))
            rows = conn.execute(
                f"SELECT project_id, payload FROM findings WHERE project_id IN ({marks})"
                " ORDER BY project_id, created_at",
                chunk,
            ).fetchall()
            for r in rows:
                if r["payload"]:
                    out.setdefault(r["project_id"], []).append(_loads(r["payload"]))
    if include_retracted:
        return out
    # A PROJECT WITH NO FINDINGS HAS NOTHING TO FILTER, and the ledger read is
    # the expensive half — so the set is narrowed BEFORE anything is loaded.
    # `out` is seeded with EVERY id, so this used to run one ledger read per
    # workspace. MEASURED on this install: 560 reads, of which 364 were for
    # projects that had no finding for a retraction to hide.
    with_findings = [pid for pid, findings in out.items() if findings]
    if not with_findings:
        return out
    # AND THE REST IN ONE QUERY. Narrowing alone still left 196 reads at 4.1 s,
    # which is the same N+1 `steps_for_projects` was written to kill, one layer
    # down. Lazily imported: `engines.memory` imports this module at its top.
    try:
        from app.engines import memory

        ledgers = memory.load_many(with_findings)
    except Exception:  # pragma: no cover - a broken ledger must not hide findings
        logger.warning("could not batch-read retractions", exc_info=True)
        ledgers = {}
    for pid in with_findings:
        ledger = ledgers.get(pid)
        gone = ledger.retracted() if ledger is not None else retracted_finding_ids(pid)
        if gone:
            out[pid] = [f for f in out[pid]
                        if not isinstance(f, dict) or f.get("id") not in gone]
    return out


def retracted_finding_ids(project_id: str) -> set[str]:
    """Finding ids the user has explicitly overturned.

    Imported lazily: `engines.memory` imports this module at its top, so a
    module-level import here is a cycle.
    """
    try:
        from app.engines import memory

        return {x for x in memory.load(project_id).retracted() if x}
    except Exception:  # pragma: no cover - a broken ledger must not hide findings
        logger.warning("could not read retractions for %s", project_id, exc_info=True)
        return set()


def project_hypotheses(project_id: str) -> list[dict[str, Any]]:
    if read_jsonl():
        return _project_records(project_id, "hypothesis")
    with connect() as conn:
        rows = conn.execute(
            "SELECT payload FROM hypotheses WHERE project_id = ?", (project_id,)
        ).fetchall()
    return [_loads(r["payload"]) for r in rows if r["payload"]]


def stats() -> dict[str, int]:
    """Row counts for every table, read FROM THE SCHEMA.

    The list used to be typed out here, and it went stale the same way
    `delete_project`'s "eleven tables" count did: `knowledge_claims` was added
    and every project's claims counted as zero wherever stats was shown. The
    table names live in SCHEMA; asking sqlite what it actually has cannot drift
    from it.
    """
    with connect() as conn:
        tables = [
            r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        return {
            # The names come from sqlite_master, never from a caller, so there
            # is nothing here to interpolate but sqlite's own identifiers.
            t: conn.execute(f'SELECT COUNT(*) AS c FROM "{t}"').fetchone()["c"]
            for t in tables
        }


# ---------------------------------------------------------------------------
# Plans (pre-registrations)
# ---------------------------------------------------------------------------
def save_plan(
    project_id: str,
    plan: dict[str, Any],
    plan_id: Optional[str] = None,
    run_id: Optional[str] = None,
) -> str:
    """Persist one plan as a pre-registration and return its id.

    Raises UnknownProject rather than auto-creating the parent: a plan filed
    against a stale id would otherwise conjure a workspace the user never made.
    """
    import uuid as _uuid

    pid = plan_id or f"plan-{_uuid.uuid4().hex[:12]}"
    with connect() as conn:
        if not conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone():
            raise UnknownProject(project_id)
        # INSERT, not INSERT OR REPLACE: a pre-registration is written once. If
        # it could be overwritten after the result was in, it would prove nothing.
        conn.execute(
            "INSERT OR IGNORE INTO plans (id, project_id, run_id, payload) VALUES (?, ?, ?, ?)",
            (pid, project_id, run_id, _dumps(plan)),
        )
    _mirror(project_id, run_id, "plan", plan, source=pid)
    return pid


def record_plan_divergence(plan_id: str, divergence: list[dict[str, Any]]) -> None:
    """Record where execution departed from the plan.

    Written to its own column so the plan itself stays untouched. A run that
    abandoned three of five pre-registered steps has to say so; rewriting the
    plan to match what happened is the failure this separation prevents.
    """
    with connect() as conn:
        conn.execute(
            "UPDATE plans SET divergence = ? WHERE id = ?", (_dumps(divergence), plan_id)
        )


def _plan_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "projectId": row["project_id"],
        "runId": row["run_id"],
        "plan": _loads(row["payload"]),
        "divergence": _loads(row["divergence"]) or [],
        "createdAt": row["created_at"],
    }


def get_plan(plan_id: str) -> Optional[dict[str, Any]]:
    with connect() as conn:
        row = conn.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
    return _plan_row(row) if row else None


def latest_plan(project_id: str) -> Optional[dict[str, Any]]:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM plans WHERE project_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (project_id,),
        ).fetchone()
    return _plan_row(row) if row else None


def project_plans(project_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM plans WHERE project_id = ? ORDER BY created_at DESC, rowid DESC",
            (project_id,),
        ).fetchall()
    return [_plan_row(r) for r in rows]


# ---------------------------------------------------------------------------
# Conversation
# ---------------------------------------------------------------------------
class UnknownProject(KeyError):
    """A write named a project that does not exist. The parent is never invented."""

    def __init__(self, project_id: str) -> None:
        super().__init__(project_id)
        self.project_id = project_id

    def __str__(self) -> str:
        return f"no such project: {self.project_id!r}"


def append_message(
    project_id: str,
    role: str,
    content: str,
    message_id: Optional[str] = None,
    step_id: Optional[str] = None,
    offered: Any = None,
    conclusion: Optional[str] = None,
) -> dict[str, Any]:
    """Persist one chat message and return it.

    `offered` is the source candidates a reply proposed. It used to be returned
    by /chat and never stored, so the list vanished on reload and the UI kept
    its own copy; the server's answer is now the one that survives.
    """
    import uuid as _uuid

    mid = message_id or f"msg-{_uuid.uuid4().hex[:12]}"
    with connect() as conn:
        # NO auto-create of the project row here. It used to INSERT one named
        # after its own id, so a chat posted to a stale or mistyped project id
        # conjured a workspace into the switcher that the user never made (and
        # could not recognise to delete). Callers validate the project first;
        # the FK is allowed to reject an orphan message.
        conn.execute(
            "INSERT OR REPLACE INTO messages "
            "(id, project_id, role, content, step_id, offered, conclusion) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (mid, project_id, role, content, step_id, _dumps(offered), conclusion or None),
        )
        row = conn.execute("SELECT * FROM messages WHERE id = ?", (mid,)).fetchone()
    _mirror(project_id, PROJECT_STREAM, "message",
            {"id": mid, "role": role, "content": content,
             "step_id": step_id, "offered": offered},
            parent=step_id, source=mid)
    return _message_row(row)


def _message_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "projectId": row["project_id"],
        "role": row["role"],
        "content": row["content"],
        "stepId": row["step_id"],
        "offered": _loads(row["offered"]) if "offered" in row.keys() else None,
        # ABSENT, NOT A VERDICT. `None` on a row written before this column
        # existed, and a client must render it as no badge: "nothing recorded"
        # and "not verified" are the two facts this field exists to keep apart.
        "conclusion": row["conclusion"] if "conclusion" in row.keys() else None,
        "createdAt": row["created_at"],
    }


def project_messages(project_id: str, limit: int = 500) -> list[dict[str, Any]]:
    """The transcript, each agent message carrying the gate verdict it earned.

    The verdict is joined in rather than duplicated onto the message row: the
    gate result is written once, keyed by message id, and this is the read side.
    Without it the UI could render a defaced reply after a reload with no way to
    say why the text had been marked — which reads as the agent being incoherent
    rather than as a claim having been caught.
    """
    with connect() as conn:
        rows = conn.execute(
            "SELECT m.*, g.payload AS gate_payload FROM messages m "
            "LEFT JOIN gate_results g ON g.finding_id = m.id AND g.project_id = m.project_id "
            "WHERE m.project_id = ? ORDER BY m.created_at, m.rowid LIMIT ?",
            (project_id, limit),
        ).fetchall()
    return [{**_message_row(r), "gate": _loads(r["gate_payload"])} for r in rows]


def clear_messages(project_id: str) -> int:
    with connect() as conn:
        return conn.execute("DELETE FROM messages WHERE project_id = ?", (project_id,)).rowcount


# ---------------------------------------------------------------------------
# Socratic history
# ---------------------------------------------------------------------------
def save_socratic(project_id: str, kind: str, payload: dict[str, Any]) -> None:
    import uuid as _uuid

    sid = f"soc-{_uuid.uuid4().hex[:12]}"
    with connect() as conn:
        # No auto-create: this used to INSERT a project row named after its own
        # id, so writing against a stale id conjured a workspace the user never
        # made and could not recognise in the switcher.
        conn.execute(
            "INSERT INTO socratic (id, project_id, kind, payload) VALUES (?, ?, ?, ?)",
            (sid, project_id, kind, _dumps(payload)),
        )
    # `id` FIRST, and always. A transcript record that cannot be traced back to
    # the row that produced it cannot be reconciled against it — the id used to
    # be minted inline here and discarded, and the Phase 4 reconciler reported
    # every socratic entry as unmatchable because of it.
    _mirror(project_id, PROJECT_STREAM, "socratic",
            {"kind": kind, **payload} if isinstance(payload, dict)
            else {"kind": kind, "payload": payload}, source=sid)


def latest_socratic(project_id: str, kind: str) -> Optional[dict[str, Any]]:
    if read_jsonl():
        # Derived from the journal rather than re-querying: "the latest" and
        # "the sequence" disagreeing about order is exactly the bug the rowid
        # tiebreak exists to prevent, and two implementations is how they come
        # to disagree.
        journal = socratic_journal(project_id, kind)
        return journal[-1] if journal else None
    with connect() as conn:
        row = conn.execute(
            "SELECT payload FROM socratic WHERE project_id = ? AND kind = ? "
            "ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (project_id, kind),
        ).fetchone()
    return _loads(row["payload"]) if row else None


def socratic_journal(project_id: str, kind: str) -> list[dict[str, Any]]:
    """The whole journal for one kind, oldest first.

    `latest_socratic` answers "the most recent entry" and `program.py` needs the
    SEQUENCE, which that cannot express — so it opened `connect()` itself and
    wrote the scan inline. That is the seam this function exists to close:
    `socratic` is on the list of tables that move to JSONL, and a caller holding
    its own SQL is a caller the migration has to find and rewrite.

    The `rowid` tiebreak is load-bearing and is why this is not a plain
    ORDER BY: `created_at` has one-second resolution, entries written inside the
    same second are otherwise unordered, and their order is the entire point of
    a journal. Any storage this moves to has to preserve insertion order for the
    same reason.
    """
    if read_jsonl():
        from app.engines import run_log
        out: list[dict[str, Any]] = []
        for rec in run_log.records_of_type(project_id, PROJECT_STREAM, "socratic"):
            body = rec.get("body")
            if isinstance(body, dict) and body.get("kind") == kind:
                # `kind` is a column, not part of the payload. It is added on
                # the way in so the record is self-describing, and taken off on
                # the way out so both stores return the same dict.
                out.append({k: v for k, v in body.items() if k != "kind"})
        return out
    with connect() as conn:
        rows = conn.execute(
            "SELECT payload FROM socratic WHERE project_id = ? AND kind = ? "
            "ORDER BY created_at ASC, rowid ASC",
            (project_id, kind),
        ).fetchall()
    # ONE BAD ROW COSTS ONE ENTRY, never the journal. `program.py` held this
    # rule at its own call site and the refactor has to carry it here rather
    # than leave it behind: a single unparseable payload taking down the whole
    # trajectory is how a run loses every recorded verdict because one of them
    # was written by a crashed process.
    out: list[dict[str, Any]] = []
    for r in rows:
        try:
            payload = _loads(r["payload"])
        except (TypeError, ValueError):
            logger.warning("unparseable socratic payload in %s/%s; skipped",
                           project_id, kind)
            continue
        if isinstance(payload, dict):
            out.append(payload)
    return out


def messages_awaiting_index(project_id: str, doc_version: int) -> list[dict[str, Any]]:
    """Messages with no current entry in the `mem` index, oldest first.

    The other real bypass. `retriever.py` held this anti-join itself, and
    `messages` is on the move list while `mem`/`mem_fts` explicitly are not —
    so this is the exact seam where the two storage layers will meet. Keeping
    the query here means the migration rewrites one function rather than
    hunting a JOIN out of the retriever.

    Returned as plain dicts rather than `sqlite3.Row`: a Row is a cursor-shaped
    object, and handing one across this boundary is how a caller comes to depend
    on the storage engine through the back door.
    """
    with connect() as conn:
        rows = conn.execute(
            "SELECT s.id AS id, s.role AS role, s.content AS content, "
            "COALESCE(strftime('%s', s.created_at), strftime('%s','now')) AS ts "
            "FROM messages s WHERE s.project_id = ? AND NOT EXISTS ("
            "  SELECT 1 FROM mem m WHERE m.project_id = s.project_id "
            "  AND m.kind = 'message' AND m.ref_id = s.id AND m.doc_version >= ?)",
            (project_id, doc_version),
        ).fetchall()
    return [{"id": r["id"], "role": r["role"], "content": r["content"],
             "ts": float(r["ts"])} for r in rows]


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
def scoped_model_id(project_id: str, model_id: str) -> str:
    """A model id that cannot collide across projects.

    `models.id` is a global PRIMARY KEY written with INSERT OR REPLACE, and the
    id was built from a caller-supplied `run_id` with no project component —
    `run_id` is an exposed `model_train` argument, so two projects passing the
    same one made project B's training silently REPOINT project A's model id at
    B's artifact (predictions from B's data returned under A's id), empty A's
    model list, and then destroy A's row when B was deleted. Both shipped
    callers happen to pass a uuid, which is not a guarantee — it is luck.

    The project is therefore part of the id itself rather than a second column:
    no schema change, no migration, and collision becomes unrepresentable.
    A colon, not a slash: the id travels in a URL path segment.
    """
    prefix = f"{project_id}:"
    return model_id if model_id.startswith(prefix) else prefix + model_id


def _model_row(payload: Any) -> dict[str, Any]:
    """One stored model payload, read honestly.

    THE WRITE LANDING IS NOT THE SAME AS THE READ RETURNING IT. The payload is
    one JSON blob, so a new contract field written by `train_and_persist` is
    stored whatever it is — but every row already on disk was written before the
    contract existed, and 69 of the 84 in the live store carry no `featureOrder`
    at all. Read raw, those rows present as models with some fields missing,
    which reads as "usable, sparsely documented". They are not usable: the
    artifact cannot be called without the ordered feature list.

    `schemas.model.backfill` is therefore applied on the way OUT, at the three
    read paths rather than at each of their callers — it fills each missing
    contract field with an UNKNOWN carrying the reason, and RE-DERIVES
    `scoreable` instead of trusting what was stored.

    What the re-derivation is worth, measured rather than claimed: no legacy row
    stores `scoreable: True`, so it changes nothing about how the 69 read today.
    What it catches is the stored `True` whose joblib is GONE — `scoreability`
    stats the file — which is every persisted champion once its workspace is
    cleaned up, and which the /models page renders as "the fitted artifact was
    KEPT and still exists on disk".
    """
    return model_schema.backfill(payload) if isinstance(payload, dict) else payload


def save_models(run_id: str, project_id: str, models: list[dict[str, Any]]) -> None:
    rows = []
    for m in models:
        if not m.get("id"):
            continue
        # The caller's row is updated in place: the id we STORE must be the id
        # the loop reports and the frontend later asks for, or the model is
        # saved under a name nothing can look up.
        m["id"] = scoped_model_id(project_id, str(m["id"]))
        rows.append((m["id"], run_id, project_id, _dumps(m)))
    with connect() as conn:
        # UPSERT, not INSERT OR REPLACE: a REPLACE deletes the row and inserts a
        # new one, which resets `created_at` to now. That column is the ONLY
        # record of when a model was made (no `trainedAt` is carried on the
        # payload — see `schemas.model.CONTRACT_FIELDS`), and `resources.py`
        # reports it to the user, so re-saving a row must not silently restate
        # its age.
        conn.executemany(
            "INSERT INTO models (id, run_id, project_id, payload) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET run_id = excluded.run_id, "
            "project_id = excluded.project_id, payload = excluded.payload",
            rows,
        )


def get_model(model_id: str) -> Optional[dict[str, Any]]:
    """One saved model, with the project it belongs to.

    The scoring route needs both: the artifact path to load, and the project to
    contain the file it is asked to score.
    """
    with connect() as conn:
        row = conn.execute(
            "SELECT payload, project_id, run_id FROM models WHERE id = ?", (model_id,)
        ).fetchone()
    if not row:
        return None
    payload = _model_row(_loads(row["payload"]) or {})
    return {**payload, "projectId": row["project_id"], "runId": row["run_id"]}


def project_models(project_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT payload FROM models WHERE project_id = ?", (project_id,)
        ).fetchall()
    return [_model_row(_loads(r["payload"])) for r in rows if r["payload"]]


# ---------------------------------------------------------------------------
# Anti-hallucination gate verdicts
# ---------------------------------------------------------------------------
def save_gate_result(
    project_id: str,
    finding_id: Optional[str],
    payload: dict[str, Any],
) -> None:
    """Persist one GateResult.to_dict() for a project.

    Keyed on the finding it gated so re-emitting the same verdict on a later
    graph chunk overwrites instead of piling up duplicate rows.
    """
    import uuid as _uuid

    gid = f"gate-{project_id}-{finding_id}" if finding_id else f"gate-{_uuid.uuid4().hex[:12]}"
    with connect() as conn:
        # No auto-create. This used to INSERT a project row named after its own
        # id, so a verdict written against a stale id conjured a workspace the
        # user never made and could not recognise in the switcher. The API layer
        # validates the project first; a genuinely orphaned write is a bug and
        # says so rather than inventing a parent.
        if not conn.execute(
            "SELECT 1 FROM projects WHERE id = ?", (project_id,)
        ).fetchone():
            raise UnknownProject(project_id)
        conn.execute(
            "INSERT OR REPLACE INTO gate_results (id, project_id, finding_id, payload) "
            "VALUES (?, ?, ?, ?)",
            (gid, project_id, finding_id, _dumps(payload)),
        )
    # `parent` is the finding this verdict judges. A gate result read without
    # the claim it was rendered on is not evidence of anything.
    _mirror(project_id, PROJECT_STREAM, "gate_result",
            {"id": gid, "finding_id": finding_id, **(payload if isinstance(payload, dict) else {})},
            parent=finding_id, source=gid)


def project_gate_results(project_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id, finding_id, payload, created_at FROM gate_results "
            "WHERE project_id = ? ORDER BY created_at, rowid",
            (project_id,),
        ).fetchall()
    return [
        {
            "id": r["id"],
            "findingId": r["finding_id"],
            "gate": _loads(r["payload"]),
            "createdAt": r["created_at"],
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Pipelines
# ---------------------------------------------------------------------------
def next_pipeline_version(pipeline_id: str) -> int:
    """Next version number for a pipeline. Versions start at 1 and never reuse."""
    with connect() as conn:
        row = conn.execute(
            "SELECT MAX(version) AS v FROM pipelines WHERE pipeline_id = ?", (pipeline_id,)
        ).fetchone()
    return int((row["v"] or 0) + 1)


def save_pipeline(
    pipeline_id: str, project_id: str, name: str, version: int, steps: list[dict[str, Any]],
    dropped: Optional[list[str]] = None, graph: Optional[dict[str, Any]] = None,
    config: Optional[dict[str, Any]] = None, provenance: Optional[dict[str, Any]] = None,
) -> None:
    """Persist one pipeline version.

    `graph` is the node graph the user designed; `steps` is its topological
    flattening and remains what the executor reads. Both are stored because
    they answer different questions: the graph is what the user edits next, the
    steps are what ran. Deriving one from the other on read would mean a
    pipeline promoted before graphs existed had no graph to show, and a graph
    edited after a run would silently rewrite the record of what ran.
    """
    with connect() as conn:
        # No auto-create: this used to INSERT a project row named after its own
        # id, so writing against a stale id conjured a workspace the user never
        # made and could not recognise in the switcher.
        conn.execute(
            "INSERT OR REPLACE INTO pipelines "
            "(pipeline_id, version, project_id, name, steps, dropped, graph, config, provenance) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (pipeline_id, version, project_id, name, _dumps(steps), _dumps(dropped),
             _dumps(graph), _dumps(config), _dumps(provenance)),
        )


def get_pipeline(pipeline_id: str, version: Optional[int] = None) -> Optional[dict[str, Any]]:
    """Fetch one pipeline version, or the latest when version is None."""
    with connect() as conn:
        if version is None:
            row = conn.execute(
                "SELECT * FROM pipelines WHERE pipeline_id = ? ORDER BY version DESC LIMIT 1",
                (pipeline_id,),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM pipelines WHERE pipeline_id = ? AND version = ?",
                (pipeline_id, version),
            ).fetchone()
    if not row:
        return None
    return {
        "pipeline_id": row["pipeline_id"],
        "version": row["version"],
        "project_id": row["project_id"],
        "name": row["name"],
        "steps": _loads(row["steps"]) or [],
        "dropped": _loads(row["dropped"]) or [],
        # None, not {}: "this pipeline predates the graph" and "this pipeline
        # has an empty graph" are different facts, and a caller that cannot
        # tell them apart will offer to edit a graph that was never designed.
        "graph": _loads(row["graph"]) if "graph" in row.keys() else None,
        "config": _loads(row["config"]) if "config" in row.keys() else None,
        # Absent on every row written before this column existed. That is
        # "nobody recorded it", which `provenance.user_asked` reports as None --
        # NOT as "the user did not ask". Opposite facts about an artifact.
        "provenance": _loads(row["provenance"]) if "provenance" in row.keys() else None,
        "created_at": row["created_at"],
    }


def all_pipelines(limit: int = 50) -> list[dict[str, Any]]:
    """Latest version of every pipeline, across every project, newest first.

    The welcome screen is not scoped to a project, so it needs the whole set.
    Joined to `projects` for the workspace name — a pipeline listed with no
    indication of where it lives is not something a user can act on.
    """
    with connect() as conn:
        rows = conn.execute(
            "SELECT p.*, pr.name AS project_name FROM pipelines p "
            "JOIN (SELECT pipeline_id, MAX(version) AS v FROM pipelines "
            "      GROUP BY pipeline_id) latest "
            "  ON p.pipeline_id = latest.pipeline_id AND p.version = latest.v "
            "LEFT JOIN projects pr ON pr.id = p.project_id "
            "ORDER BY p.created_at DESC, p.rowid DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [
        {
            "pipelineId": r["pipeline_id"],
            "version": r["version"],
            "projectId": r["project_id"],
            "projectName": r["project_name"],
            "name": r["name"],
            "steps": _loads(r["steps"]) or [],
            "createdAt": r["created_at"],
        }
        for r in rows
    ]


def all_models(limit: int = 50) -> list[dict[str, Any]]:
    """Every recorded model experiment, across projects, newest first."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT m.payload, m.project_id, pr.name AS project_name "
            "FROM models m LEFT JOIN projects pr ON pr.id = m.project_id "
            "ORDER BY m.rowid DESC LIMIT ?",
            (limit,),
        ).fetchall()
    out = []
    for r in rows:
        payload = _loads(r["payload"])
        if isinstance(payload, dict):
            out.append({**_model_row(payload), "projectId": r["project_id"],
                        "projectName": r["project_name"]})
    return out


def list_pipelines(project_id: str) -> list[dict[str, Any]]:
    """Latest version of each pipeline in a project."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT p.* FROM pipelines p "
            "JOIN (SELECT pipeline_id, MAX(version) AS v FROM pipelines "
            "      WHERE project_id = ? GROUP BY pipeline_id) latest "
            "  ON p.pipeline_id = latest.pipeline_id AND p.version = latest.v "
            "ORDER BY p.created_at DESC, p.rowid DESC",
            (project_id,),
        ).fetchall()
    return [
        {
            "pipelineId": r["pipeline_id"], "version": r["version"], "name": r["name"],
            "stepCount": len(_loads(r["steps"]) or []), "createdAt": r["created_at"],
        }
        for r in rows
    ]


def pipeline_versions(pipeline_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT version, name, steps, created_at FROM pipelines "
            "WHERE pipeline_id = ? ORDER BY version DESC",
            (pipeline_id,),
        ).fetchall()
    return [
        {"version": r["version"], "name": r["name"],
         "stepCount": len(_loads(r["steps"]) or []), "createdAt": r["created_at"]}
        for r in rows
    ]


def save_pipeline_run(run_id: str, pipeline_id: str, project_id: str, payload: dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO pipeline_runs (id, pipeline_id, project_id, payload) "
            "VALUES (?, ?, ?, ?)",
            (run_id, pipeline_id, project_id, _dumps(payload)),
        )
    _mirror(project_id, run_id, "pipeline_run",
            {"id": run_id, "pipeline_id": pipeline_id,
             **(payload if isinstance(payload, dict) else {"payload": payload})},
            source=run_id)


def pipeline_runs(pipeline_id: str, limit: int = 50) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT payload FROM pipeline_runs WHERE pipeline_id = ? "
            "ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (pipeline_id, limit),
        ).fetchall()
    return [_loads(r["payload"]) for r in rows if r["payload"]]


def get_pipeline_run(run_id: str) -> Optional[dict[str, Any]]:
    with connect() as conn:
        row = conn.execute(
            "SELECT pipeline_id, project_id, payload FROM pipeline_runs WHERE id = ?",
            (run_id,),
        ).fetchone()
    if not row:
        return None
    return {
        **(_loads(row["payload"]) or {}),
        "pipelineId": row["pipeline_id"], "projectId": row["project_id"],
    }


def set_pipeline_control(run_id: str, requested: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO pipeline_controls (run_id, requested) VALUES (?, ?) "
            "ON CONFLICT(run_id) DO UPDATE SET requested=excluded.requested, updated_at=datetime('now')",
            (run_id, requested),
        )


def get_pipeline_control(run_id: str) -> str:
    with connect() as conn:
        row = conn.execute("SELECT requested FROM pipeline_controls WHERE run_id = ?", (run_id,)).fetchone()
    return str(row["requested"]) if row else "running"


def save_pipeline_progress(run_id: str, pipeline_id: str, project_id: str, payload: dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO pipeline_runs (id, pipeline_id, project_id, payload) VALUES (?, ?, ?, ?)",
            (run_id, pipeline_id, project_id, _dumps(payload)),
        )


# ---------------------------------------------------------------------------
# The run graph — see the `run_nodes` / `run_edges` comment in SCHEMA
#
# These three functions are the whole persistence surface. Everything that
# BUILDS a graph lives in `app/engines/run_graph.py`; everything that WALKS one
# already lives in `app/engines/graph.py`. This file only moves rows.
# ---------------------------------------------------------------------------
def save_run_graph(project_id: str, run_id: str, graph: Any) -> int:
    """Write a graph fragment. NEVER raises; returns rows written.

    A PERSISTENCE ERROR RECORDS ITSELF AND THE RUN CONTINUES. That is the
    lesson the current code has backwards: `create_run` is called from inside a
    `save_models` exception handler, so the durable record only gets written
    when something else has already gone wrong. Here the write is the normal
    path and the failure is the exception -- logged at warning, never raised,
    because losing an analysis to protect the note about the analysis is the
    wrong trade every time.

    Idempotent by construction, so a fragment may be re-offered: a node
    conflict counts an observation, an edge conflict is a no-op. Node `attrs`
    are written ONCE, by the first observation.

    THAT USED TO SAY A SECOND OBSERVATION *CANNOT* CARRY DIFFERENT ATTRIBUTES,
    "because every id in this graph is content-addressed enough". Verified by
    execution rather than read, and it is not true of file nodes: the id is
    `file:<path>@<sha12>`, and `run_graph.classify` decides `type` and
    `typeBasis` from `derived` / `given`, NEITHER of which is in the id. The
    same bytes at the same path, seen once as a step's INPUT and once as a
    step's OUTPUT, are one node with two attribute sets, and the first one
    wins. 137 of the 167 file and dataset nodes in the live corpus carry
    `observations > 1`, so the second observation is the normal case, not an
    edge.

    IT IS STILL FIRST-WINS, AND THAT IS STILL THE RIGHT CHOICE -- an update
    would make the LAST writer authoritative, which is worse: `record_result`
    re-adds every step as a bare stub with no attrs, so last-wins would empty
    the per-step contract at the end of every run. What changed is that the
    justification is now the tradeoff instead of a property the ids do not
    have.

    `kind` IS NOT OVERWRITTEN EITHER, and something depends on that. A run's
    steps are first recorded with the kind they earned -- `transform`, `test`,
    `tool_call` -- and then referred to again at the end of the run by a stub
    that only exists so the answer's edge has a node to point at. The stub
    cannot know the kind and does not guess well; the FIRST writer's kind is
    the one that stands. `test_a_derived_file_names_the_file_it_came_from`
    fails if this changes.
    """
    nodes = list(getattr(graph, "nodes", None) or [])
    edges = list(getattr(graph, "edges", None) or [])
    if not nodes and not edges:
        return 0
    written = 0
    try:
        with connect() as conn:
            for n in nodes:
                cur = conn.execute(
                    "INSERT INTO run_nodes "
                    "(project_id, node_id, run_id, kind, label, attrs, first_seen) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(project_id, node_id) DO UPDATE SET "
                    "observations = observations + 1, "
                    "label = CASE WHEN run_nodes.label = '' THEN excluded.label "
                    "             ELSE run_nodes.label END",
                    (project_id, n.id, run_id, n.kind, n.label or "",
                     _dumps(n.attrs or {}), n.first_seen),
                )
                written += cur.rowcount or 0
            for e in edges:
                cur = conn.execute(
                    "INSERT INTO run_edges "
                    "(project_id, source, target, kind, run_id, basis, weight, "
                    " directed, attrs, caveat) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(project_id, source, target, kind) DO NOTHING",
                    (project_id, e.source, e.target, e.kind, run_id, e.basis,
                     e.weight, 1 if e.directed else 0, _dumps(e.attrs or {}),
                     e.caveat or ""),
                )
                written += cur.rowcount or 0
    except Exception as exc:  # never worth the run
        logger.warning("run graph not persisted for %s/%s: %s", project_id, run_id, exc)
        return 0
    return written


def load_run_graph(project_id: str, run_id: Optional[str] = None) -> Any:
    """The project's run graph, or one run's slice of it, as a `graph.Graph`.

    `run_id` filters on the run that FIRST observed each row. A slice is
    therefore what this run contributed, not everything it could see -- and the
    unfiltered project graph is the one to walk when the question crosses runs,
    which every lineage question does.
    """
    from app.engines.graph import Graph

    where = "project_id = ?"
    params: list[Any] = [project_id]
    if run_id:
        where += " AND run_id = ?"
        params.append(run_id)
    with connect() as conn:
        nodes = conn.execute(
            f"SELECT node_id, kind, label, attrs, first_seen, observations "
            f"FROM run_nodes WHERE {where}", params).fetchall()
        edges = conn.execute(
            f"SELECT source, target, kind, basis, weight, directed, attrs, caveat "
            f"FROM run_edges WHERE {where}", params).fetchall()
    return Graph.from_dict({
        "graph": "run",
        "projectId": project_id,
        "nodes": [{"id": r["node_id"], "kind": r["kind"], "label": r["label"],
                   "attrs": _loads(r["attrs"]) or {}, "first_seen": r["first_seen"],
                   "observations": r["observations"]} for r in nodes],
        "edges": [{"source": r["source"], "target": r["target"], "kind": r["kind"],
                   "basis": r["basis"], "weight": r["weight"],
                   "directed": bool(r["directed"]), "attrs": _loads(r["attrs"]) or {},
                   "caveat": r["caveat"]} for r in edges],
    })


def run_graph_nodes(project_id: str, kind: str,
                    label: Optional[str] = None,
                    run_id: Optional[str] = None) -> list[dict[str, Any]]:
    """Nodes of one kind, optionally at one label or from one run.

    The one place SQL beats the graph object: "has anything ever been written
    at this path" has to be answered BEFORE the node is built, to decide
    whether this write supersedes an earlier one.

    `run_id` exists so a per-step lookup stays O(this run) rather than
    O(everything this project has ever done). Without it the cost of recording
    step n grows with the project's whole history, which is the quiet way a
    record-keeping feature becomes the slowest thing in a long project.
    """
    sql = "SELECT node_id, kind, label, attrs, run_id, created_at, rowid " \
          "FROM run_nodes WHERE project_id = ? AND kind = ?"
    params: list[Any] = [project_id, kind]
    if label is not None:
        sql += " AND label = ?"
        params.append(label)
    if run_id is not None:
        sql += " AND run_id = ?"
        params.append(run_id)
    sql += " ORDER BY created_at, rowid"
    with connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    # `seq` TRAVELS, and `created_at` ALONE WOULD NOT HAVE DONE. A version
    # history that merges two kinds -- the same path recorded once as a
    # `dataset` a run was handed and once as a `file` a run wrote -- cannot
    # order itself out of two separate result sets without a key. The obvious
    # key is the timestamp, and `datetime('now')` has ONE-SECOND granularity,
    # so two versions of a fast-written file tie and the merge falls back to
    # whatever the tiebreak happens to be. Measured: it reversed a `supersedes`
    # assertion on the first run. The insertion order is the real answer and
    # it is one more column.
    return [{"id": r["node_id"], "kind": r["kind"], "label": r["label"],
             "attrs": _loads(r["attrs"]) or {}, "runId": r["run_id"],
             "createdAt": r["created_at"], "seq": r["rowid"]} for r in rows]


# ---------------------------------------------------------------------------
# Labels — human judgements about rows (see the two tables in SCHEMA)
# ---------------------------------------------------------------------------
class LabelError(ValueError):
    """A label batch that cannot be stored, with a message that says what to send.

    Every message raised below names the field AND the accepted values, because
    the caller is a person filling in a form or an agent composing a call, and a
    refusal that does not say what would have worked costs the whole turn.
    """


#: What a person can say about a row. `unsure` is a THIRD state and not a polite
#: `normal`: it records that somebody looked and could not tell, which is
#: different evidence from nobody looking (no row at all) and must not be counted
#: into either class. Collapsing it into `normal` would inflate the negatives
#: that precision is measured against.
VERDICTS: tuple[str, ...] = ("anomaly", "normal", "unsure")

#: The classes a supervised score is actually computed over. Derived from
#: VERDICTS rather than restated, so a fourth verdict cannot silently become a
#: positive by being typed into a second list.
SCORABLE_VERDICTS: tuple[str, ...] = tuple(v for v in VERDICTS if v != "unsure")

#: HOW THE SAMPLE WAS DRAWN, and what that permits. This is the load-bearing
#: fact of this whole area: the same 50 judgements support a precision estimate,
#: both scores, or nothing that generalises at all — depending only on which rows
#: were put in front of the person. Stored per sample, published to every caller,
#: never inferred.
#:
#: `supportsRecall` is the one that gets assumed. Recall needs information about
#: rows the detector did NOT flag; a sample drawn from the flagged rows contains
#: none of that, at any sample size, and no amount of further labelling of
#: flagged rows fixes it.
SAMPLING_METHODS: dict[str, dict[str, Any]] = {
    "random": {
        "supportsPrecision": True,
        "supportsRecall": True,
        "meaning": (
            "rows drawn uniformly at random from the whole file, so the labelled "
            "rows stand in for the unlabelled ones"
        ),
        "caveat": (
            "on a low base rate a random draw holds almost no positives — 50 rows "
            "at a 1% rate is about 0.5 expected anomalies — so recall computed from "
            "it rests on a handful of rows or on none, and its true interval is far "
            "wider than the point estimate looks"
        ),
    },
    "flagged_by_detector": {
        "supportsPrecision": True,
        "supportsRecall": False,
        "meaning": (
            "only rows a detector had already flagged were shown to the labeller, "
            "so every judgement here is about a prediction that was made"
        ),
        "caveat": (
            "this sample CANNOT SUPPORT RECALL. It holds no information about the "
            "rows the detector passed over, so its misses are unobserved and no "
            "recall figure — not even a bad one — can be computed from it. Use it "
            "for precision on the flagged set; for recall, add a random or "
            "exhaustive_slice sample."
        ),
    },
    "exhaustive_slice": {
        "supportsPrecision": True,
        "supportsRecall": True,
        "meaning": (
            "every row of a stated slice (one day, one branch, one file segment) "
            "was reviewed, so within that slice nothing is unobserved"
        ),
        "caveat": (
            "precision and recall hold FOR THAT SLICE and say nothing about the "
            "rest of the file; name the slice in the note, or the next reader "
            "cannot tell what the numbers are about"
        ),
    },
    "analyst_selected": {
        "supportsPrecision": False,
        "supportsRecall": False,
        "meaning": (
            "rows a person chose to look at — the interesting ones, the ones a "
            "colleague mentioned, the ones that looked wrong"
        ),
        "caveat": (
            "this is NOT A GENERAL-PURPOSE EVALUATION SET. The selection depends on "
            "what the analyst already suspected, so neither precision nor recall "
            "computed from it generalises to the file. It is worked examples and a "
            "smoke test; it is not a benchmark."
        ),
    },
}


def _labelled_rows(conn: sqlite3.Connection, sample_id: str) -> dict[int, str]:
    return {
        int(r["row_index"]): r["verdict"]
        for r in conn.execute(
            "SELECT row_index, verdict FROM labels WHERE sample_id = ? "
            "ORDER BY row_index",
            (sample_id,),
        )
    }


def _sample_row_to_dict(row: sqlite3.Row, labels: dict[int, str]) -> dict[str, Any]:
    """One sample, its judgements, and the denominator they are a fraction of.

    An explicit allow-list like `_project_row_to_dict`, and for the same reason:
    a column added by migration is invisible until it is named here, which is how
    a write lands and the read drops it.
    """
    method = SAMPLING_METHODS.get(row["method"], {})
    total = row["file_row_count"]
    counts = {v: sum(1 for x in labels.values() if x == v) for v in VERDICTS}
    return {
        "id": row["id"],
        "fileSha256": row["file_sha256"],
        "fileName": row["file_name"],
        "method": row["method"],
        "methodNote": row["method_note"],
        # Carried WITH the sample rather than looked up by whoever renders it, so
        # there is no way to show a flagged-rows sample without the sentence
        # saying it cannot give recall.
        "supportsPrecision": bool(method.get("supportsPrecision")),
        "supportsRecall": bool(method.get("supportsRecall")),
        "meaning": method.get("meaning", ""),
        "caveat": method.get("caveat", ""),
        "labelledBy": row["labelled_by"],
        "labelledAt": row["created_at"],
        # Only rows a person actually judged. A missing index is an ABSENT
        # judgement, not a negative one.
        "labels": labels,
        "labelledCount": len(labels),
        "counts": counts,
        # None, never 0: "the file's size was never stated" is not "the file has
        # no rows", and the second one makes partial coverage read as complete.
        "rowCount": total,
        "unlabelledCount": (total - len(labels)) if total is not None else None,
        "coverage": (len(labels) / total) if total else None,
    }


def save_label_sample(
    project_id: str,
    *,
    file_sha256: str,
    labels: dict[Any, Any],
    method: str,
    sample_id: Optional[str] = None,
    file_name: str = "",
    method_note: str = "",
    file_row_count: Optional[int] = None,
    labelled_by: str = "",
) -> dict[str, Any]:
    """Record one batch of human judgements about rows of one file.

    Validation lives HERE and not in the route, because the route is not the only
    caller worth protecting — the strategies agent and any future importer come
    through this function too, and a second copy of the accepted-method list is
    the duplicate-fact defect this codebase keeps paying for.
    """
    import uuid as _uuid

    sample_id = sample_id or f"lbl-{_uuid.uuid4().hex[:12]}"
    sha = (file_sha256 or "").strip().lower()
    if not sha:
        raise LabelError(
            "fileSha256 is required: labels are filed under the file's CONTENT and "
            "not its path, so that a re-uploaded file cannot inherit judgements "
            "that were made about different rows"
        )
    if method not in SAMPLING_METHODS:
        raise LabelError(
            "method must say how these rows were chosen — "
            + "; ".join(
                f"{name} ({m['meaning']})" for name, m in SAMPLING_METHODS.items()
            )
        )
    if not labels:
        raise LabelError(
            "labels is empty: send at least one {rowIndex: verdict} pair, verdicts "
            f"being one of {', '.join(VERDICTS)}. An empty batch would record a "
            "sample that says nothing, which then reads as 'looked, found nothing'."
        )

    clean: dict[int, str] = {}
    for key, verdict in labels.items():
        try:
            index = int(key)
        except (TypeError, ValueError):
            raise LabelError(
                f"row index {key!r} is not an integer; a row is named by its 0-based "
                "position in the file whose sha256 you sent"
            )
        if index < 0:
            raise LabelError(f"row index {index} is negative; rows are 0-based")
        if file_row_count is not None and index >= file_row_count:
            raise LabelError(
                f"row index {index} is past the end of a {file_row_count}-row file; "
                "either the rowCount or the indices are about a different file"
            )
        if verdict not in VERDICTS:
            raise LabelError(
                f"verdict {verdict!r} on row {index} is not one of "
                f"{', '.join(VERDICTS)}. There is deliberately no verdict meaning "
                "'not looked at' — leave that row out and it stays unlabelled."
            )
        clean[index] = verdict

    with connect() as conn:
        if not conn.execute(
            "SELECT 1 FROM projects WHERE id = ?", (project_id,)
        ).fetchone():
            # Checked before the write rather than left to the foreign key,
            # because labels die with their project: a batch filed under an id
            # that does not exist would be evidence nothing ever deletes.
            raise LabelError(
                f"no project {project_id!r}; labels are stored inside a workspace "
                "and are destroyed with it"
            )
        if file_row_count is not None:
            # The same bytes always hold the same number of rows, so two samples
            # over one sha256 that disagree about the denominator cannot both be
            # right — and the wrong one would silently move every coverage figure
            # computed afterwards. Refuse rather than pick a winner.
            prior = conn.execute(
                "SELECT file_row_count FROM label_samples WHERE project_id = ? "
                "AND file_sha256 = ? AND file_row_count IS NOT NULL LIMIT 1",
                (project_id, sha),
            ).fetchone()
            if prior and prior[0] != file_row_count:
                raise LabelError(
                    f"an earlier sample over this file said it has {prior[0]} rows "
                    f"and this one says {file_row_count}; the sha256 says they are "
                    "the same bytes, so one of the two counts is about another file"
                )
        conn.execute(
            "INSERT INTO label_samples (id, project_id, file_sha256, file_name, "
            "method, method_note, file_row_count, labelled_by) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (sample_id, project_id, sha, file_name, method, method_note,
             file_row_count, labelled_by),
        )
        conn.executemany(
            "INSERT INTO labels (sample_id, row_index, verdict) VALUES (?, ?, ?)",
            [(sample_id, i, v) for i, v in sorted(clean.items())],
        )
        row = conn.execute(
            "SELECT * FROM label_samples WHERE id = ?", (sample_id,)
        ).fetchone()
        return _sample_row_to_dict(row, _labelled_rows(conn, sample_id))


def list_label_samples(
    project_id: str, file_sha256: Optional[str] = None
) -> list[dict[str, Any]]:
    """Every label sample in a workspace, newest first; one file's if asked."""
    sql = "SELECT * FROM label_samples WHERE project_id = ?"
    params: list[Any] = [project_id]
    if file_sha256:
        sql += " AND file_sha256 = ?"
        params.append(file_sha256.strip().lower())
    sql += " ORDER BY created_at DESC, rowid DESC"
    with connect() as conn:
        rows = conn.execute(sql, params).fetchall()
        return [_sample_row_to_dict(r, _labelled_rows(conn, r["id"])) for r in rows]


def labels_for_file(project_id: str, file_sha256: str) -> dict[str, Any]:
    """Every judgement made about one file's rows, and what they are worth.

    THE interface for anything that wants to score a detector against human
    truth. It returns the samples separately AND a merged view, and the merged
    view carries its sampling frame rather than hiding it, because the merge is
    where the honesty is usually lost: a flagged batch and a random batch added
    together give a precision number over a frame nobody can state.

    Three things a caller must not have to remember, so they are returned:
      * `rowCount` is None when nobody said how big the file is. Not 0. "50 of ?"
        is the truth; "50 of 50" is a lie the caller cannot detect.
      * `unlabelled` is a COUNT of rows nobody judged, and they are not
        negatives. `labels` holds only judged rows, so a missing index is an
        absent judgement — `labels.get(i, "normal")` is the bug this area exists
        to prevent.
      * `supportsRecall` is False as soon as ONE contributing sample cannot
        support it, and `recallBlockedBy` names which. A merged set is only as
        general as its narrowest frame.
    """
    samples = list_label_samples(project_id, file_sha256)

    merged: dict[int, str] = {}
    conflicts: list[int] = []
    for sample in samples:
        for index, verdict in sample["labels"].items():
            if index in merged and merged[index] != verdict:
                # Two people — or one person twice — judged the same row
                # differently. Last-writer-wins would invent an agreement that
                # does not exist, so the row is reported as disputed and drops
                # out of the merge entirely.
                conflicts.append(index)
            merged.setdefault(index, verdict)
    for index in conflicts:
        merged.pop(index, None)

    stated = [s["rowCount"] for s in samples if s["rowCount"] is not None]
    row_count = stated[0] if stated else None
    counts = {v: sum(1 for x in merged.values() if x == v) for v in VERDICTS}

    return {
        "fileSha256": (file_sha256 or "").strip().lower(),
        "samples": samples,
        "labels": merged,
        "labelledCount": len(merged),
        "disputedRows": sorted(set(conflicts)),
        "counts": counts,
        "rowCount": row_count,
        "unlabelled": (row_count - len(merged)) if row_count is not None else None,
        "coverage": (len(merged) / row_count) if row_count else None,
        # False for a file with no samples too, which is the right answer: no
        # judgements support no supervised score at all, and that has to look
        # different from "supported, and the score came out zero".
        "supportsPrecision": any(s["supportsPrecision"] for s in samples),
        "supportsRecall": bool(samples) and all(s["supportsRecall"] for s in samples),
        "recallBlockedBy": sorted({s["method"] for s in samples if not s["supportsRecall"]}),
        "methods": sorted({s["method"] for s in samples}),
        "caveats": [f"{s['method']}: {s['caveat']}" for s in samples if s["caveat"]],
    }


def delete_label_sample(project_id: str, sample_id: str) -> bool:
    """Forget one sample and its judgements. Scoped to the project on purpose."""
    with connect() as conn:
        cur = conn.execute(
            "DELETE FROM label_samples WHERE id = ? AND project_id = ?",
            (sample_id, project_id),
        )
    return cur.rowcount > 0
