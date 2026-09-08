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
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

from app.config import settings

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
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_msg_project ON messages(project_id, created_at);

-- Socratic framing / hypothesis challenges, so the thinking-partner history
-- survives a restart alongside the rest of the research program.
CREATE TABLE IF NOT EXISTS socratic (
    id          TEXT PRIMARY KEY,
    project_id  TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,           -- 'framing' | 'challenge'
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
"""


def db_path() -> Path:
    return settings.WORKSPACE_ROOT / "labrynn.db"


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
        db_path().parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(db_path(), timeout=15.0)
        try:
            # WAL must be set outside a transaction and persists on the file.
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.executescript(SCHEMA)
            conn.commit()
        finally:
            conn.close()
        _INITIALISED = True
        logger.info("SQLite store ready at %s", db_path())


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
    with connect() as conn:
        cur = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------
def create_run(run_id: str, project_id: str, objective: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO runs (id, project_id, objective, status) VALUES (?, ?, ?, 'running')",
            (run_id, project_id, objective),
        )


def finish_run(run_id: str, status: str = "complete", error: Optional[str] = None) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE runs SET status = ?, error = ?, finished_at = datetime('now') WHERE id = ?",
            (status, error, run_id),
        )


def save_run_state(run_id: str, state: dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute("UPDATE runs SET state = ? WHERE id = ?", (_dumps(state), run_id))


def latest_run(project_id: str) -> Optional[dict[str, Any]]:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM runs WHERE project_id = ? ORDER BY started_at DESC LIMIT 1",
            (project_id,),
        ).fetchone()
    if not row:
        return None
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


# ---------------------------------------------------------------------------
# Steps / findings / hypotheses
# ---------------------------------------------------------------------------
def append_step(run_id: str, project_id: str, seq: int, step: dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO steps (id, run_id, project_id, seq, payload) VALUES (?, ?, ?, ?, ?)",
            (step.get("id") or f"{run_id}-{seq}", run_id, project_id, seq, _dumps(step)),
        )


def save_finding(run_id: str, project_id: str, finding: dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO findings (id, run_id, project_id, payload) VALUES (?, ?, ?, ?)",
            (finding.get("id"), run_id, project_id, _dumps(finding)),
        )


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


def project_steps(project_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT payload FROM steps WHERE project_id = ? ORDER BY seq", (project_id,)
        ).fetchall()
    return [_loads(r["payload"]) for r in rows if r["payload"]]


def project_findings(project_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT payload FROM findings WHERE project_id = ? ORDER BY created_at", (project_id,)
        ).fetchall()
    return [_loads(r["payload"]) for r in rows if r["payload"]]


def project_hypotheses(project_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT payload FROM hypotheses WHERE project_id = ?", (project_id,)
        ).fetchall()
    return [_loads(r["payload"]) for r in rows if r["payload"]]


def stats() -> dict[str, int]:
    with connect() as conn:
        return {
            table: conn.execute(f"SELECT COUNT(*) AS c FROM {table}").fetchone()["c"]
            for table in ("projects", "runs", "steps", "findings", "hypotheses", "messages", "socratic", "models")
        }


# ---------------------------------------------------------------------------
# Conversation
# ---------------------------------------------------------------------------
def append_message(
    project_id: str,
    role: str,
    content: str,
    message_id: Optional[str] = None,
    step_id: Optional[str] = None,
) -> dict[str, Any]:
    """Persist one chat message and return it."""
    import uuid as _uuid

    mid = message_id or f"msg-{_uuid.uuid4().hex[:12]}"
    with connect() as conn:
        # The project row must exist for the FK; a chat can start before a run.
        conn.execute(
            "INSERT INTO projects (id, name) VALUES (?, ?) ON CONFLICT(id) DO NOTHING",
            (project_id, project_id),
        )
        conn.execute(
            "INSERT OR REPLACE INTO messages (id, project_id, role, content, step_id) "
            "VALUES (?, ?, ?, ?, ?)",
            (mid, project_id, role, content, step_id),
        )
        row = conn.execute("SELECT * FROM messages WHERE id = ?", (mid,)).fetchone()
    return _message_row(row)


def _message_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "projectId": row["project_id"],
        "role": row["role"],
        "content": row["content"],
        "stepId": row["step_id"],
        "createdAt": row["created_at"],
    }


def project_messages(project_id: str, limit: int = 500) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM messages WHERE project_id = ? ORDER BY created_at, rowid LIMIT ?",
            (project_id, limit),
        ).fetchall()
    return [_message_row(r) for r in rows]


def clear_messages(project_id: str) -> int:
    with connect() as conn:
        return conn.execute("DELETE FROM messages WHERE project_id = ?", (project_id,)).rowcount


# ---------------------------------------------------------------------------
# Socratic history
# ---------------------------------------------------------------------------
def save_socratic(project_id: str, kind: str, payload: dict[str, Any]) -> None:
    import uuid as _uuid

    with connect() as conn:
        conn.execute(
            "INSERT INTO projects (id, name) VALUES (?, ?) ON CONFLICT(id) DO NOTHING",
            (project_id, project_id),
        )
        conn.execute(
            "INSERT INTO socratic (id, project_id, kind, payload) VALUES (?, ?, ?, ?)",
            (f"soc-{_uuid.uuid4().hex[:12]}", project_id, kind, _dumps(payload)),
        )


def latest_socratic(project_id: str, kind: str) -> Optional[dict[str, Any]]:
    with connect() as conn:
        row = conn.execute(
            "SELECT payload FROM socratic WHERE project_id = ? AND kind = ? "
            "ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (project_id, kind),
        ).fetchone()
    return _loads(row["payload"]) if row else None


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
def save_models(run_id: str, project_id: str, models: list[dict[str, Any]]) -> None:
    with connect() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO models (id, run_id, project_id, payload) VALUES (?, ?, ?, ?)",
            [(m.get("id"), run_id, project_id, _dumps(m)) for m in models if m.get("id")],
        )


def project_models(project_id: str) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT payload FROM models WHERE project_id = ?", (project_id,)
        ).fetchall()
    return [_loads(r["payload"]) for r in rows if r["payload"]]
