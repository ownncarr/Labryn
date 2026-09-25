"""Count the LIVE corpus without writing to it.

Opened `mode=ro` through a URI, so a probe that accidentally imports this after
repointing `LABRYNN_STATE_DIR` still reads the real database and still cannot
write it. Run it before and after a measurement session: if a number moves, the
session wrote to the corpus.

    python scripts/benchmarks/field05/corpus.py before
"""
from __future__ import annotations

import json
import os
import pathlib
import sqlite3
import sys

sys.path.insert(0, os.getcwd())

TABLES = ("projects", "runs", "steps", "messages", "run_nodes", "run_edges",
          "plans", "pipelines", "findings", "gate_results", "artifacts")


def live_db() -> pathlib.Path:
    # The LIVE root, whatever the environment now says: measured with the env
    # override removed, because the point is to prove the real corpus is intact.
    saved = os.environ.pop("LABRYNN_STATE_DIR", None)
    saved_ws = os.environ.pop("WORKSPACE_ROOT", None)
    try:
        import importlib

        import app.config as cfg
        importlib.reload(cfg)
        return cfg.state_root() / "labrynn.db"
    finally:
        if saved is not None:
            os.environ["LABRYNN_STATE_DIR"] = saved
        if saved_ws is not None:
            os.environ["WORKSPACE_ROOT"] = saved_ws


def counts(db: pathlib.Path) -> dict:
    uri = "file:" + db.as_posix() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    out = {}
    for t in TABLES:
        try:
            out[t] = conn.execute("SELECT COUNT(*) FROM " + t).fetchone()[0]
        except sqlite3.Error as exc:
            out[t] = f"ERR {exc}"
    try:
        out["_run_status"] = dict(
            conn.execute("SELECT status, COUNT(*) FROM runs GROUP BY status").fetchall())
    except sqlite3.Error as exc:
        out["_run_status"] = f"ERR {exc}"
    conn.close()
    return out


if __name__ == "__main__":
    db = live_db()
    print(db)
    print(json.dumps(counts(db), indent=2))
