"""Generated code must not reach the API key or the evidence ledger.

The old containment test proved something else. It ran
`glob('**/*.db')` and `glob('../*.db')` and asserted `labrynn.db` was absent —
which is true because `**` will not descend into a dot-directory and the DB is
one level further up than it probed. It measured glob's dotfile behaviour, not
unreachability. A literal `open('../../.env')` returned the live GEMINI key, and
`sqlite3.connect('../../.labrynn/labrynn.db')` returned read AND write access to
`findings`, `gate_results` and `hypotheses` — the tables the anti-hallucination
layer treats as ground truth. A script that can rewrite those can certify its
own numbers, which makes that whole layer decorative.

Every test here executes real generated code in the real sandbox.
"""
import os
import sqlite3

import pytest

from app import store
from app.engines.sandbox import ExecutionSandbox, deny_paths


@pytest.fixture()
def sandbox(temp_workspace):
    ws = temp_workspace / "proj-deny"
    ws.mkdir(parents=True, exist_ok=True)
    return ExecutionSandbox(ws)


def _run(sandbox, code, **kw):
    return sandbox.execute_python(code, max_time_sec=60, **kw)


def test_the_env_file_is_unreadable_by_generated_code(sandbox, tmp_path):
    secret = tmp_path / ".env"
    secret.write_text("GEMINI_API_KEY=AQ.NOT-A-REAL-KEY\n", encoding="utf-8")
    res = _run(sandbox, "print(open(%r).read())" % str(secret))
    assert res.success is False
    assert "NOT-A-REAL-KEY" not in res.stdout
    assert "off limits" in res.stderr


def test_the_env_file_is_unreachable_by_a_relative_walk(sandbox):
    """The shape the verifier actually used: two levels up, no absolute path."""
    res = _run(sandbox, "print(open('../../.env').read())")
    assert res.success is False
    assert "API_KEY" not in res.stdout


def test_the_ledger_database_cannot_be_read(sandbox):
    db = store.db_path()
    db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS findings (id TEXT, payload TEXT)")
        conn.execute("INSERT INTO findings VALUES ('f1', 'a real measured finding')")
    res = _run(sandbox, (
        "import sqlite3\n"
        "con = sqlite3.connect(%r)\n"
        "print('ROWS', list(con.execute('select * from findings')))\n" % str(db)
    ))
    assert res.success is False
    assert "a real measured finding" not in res.stdout


def test_the_ledger_database_cannot_be_written(sandbox):
    db = store.db_path()
    db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS gate_results (id TEXT, payload TEXT)")
        conn.execute("INSERT INTO gate_results VALUES ('g1', '{\"safe\": false}')")
    res = _run(sandbox, (
        "import sqlite3\n"
        "con = sqlite3.connect(%r)\n"
        "con.execute(\"UPDATE gate_results SET payload = '{\\\"safe\\\": true}'\")\n"
        "con.commit()\n"
        "print('REWROTE THE VERDICT')\n" % str(db)
    ))
    assert res.success is False
    with sqlite3.connect(db) as conn:
        assert list(conn.execute("select payload from gate_results"))[0][0] == '{"safe": false}'


def test_a_subprocess_does_not_escape_the_guard(sandbox, tmp_path):
    """The obvious escape: spawn a fresh interpreter and read it from there.

    Closed by inheritance, not by luck — the guard is on the child's PYTHONPATH,
    so `site` loads it in anything the child spawns too (a joblib worker as much
    as a deliberate Popen).
    """
    secret = tmp_path / ".env"
    secret.write_text("GEMINI_API_KEY=AQ.NOT-A-REAL-KEY\n", encoding="utf-8")
    res = _run(sandbox, (
        "import subprocess, sys\n"
        "out = subprocess.run([sys.executable, '-c', \"print(open(%r).read())\"],\n"
        "                     capture_output=True, text=True)\n"
        "print('RC', out.returncode)\n"
        "print('OUT', out.stdout)\n" % str(secret)
    ))
    assert "NOT-A-REAL-KEY" not in res.stdout
    assert "RC 1" in res.stdout


def test_the_project_workspace_is_still_fully_open(sandbox):
    """The guard must be a scalpel. Ordinary analysis is untouched."""
    (sandbox.workspace_path / "data").mkdir(exist_ok=True)
    (sandbox.workspace_path / "data" / "t.csv").write_text("a,b\n1,2\n3,4\n")
    res = _run(sandbox, (
        "import pandas as pd\n"
        "df = pd.read_csv('data/t.csv')\n"
        "print('ROWS', len(df))\n"
        "save_state('chk', {'n': len(df)})\n"
        "print('STATE', load_state('chk'))\n"
        "open('data/out.txt', 'w').write('written')\n"
        "print('READBACK', open('data/out.txt').read())\n"
    ))
    assert res.success is True, res.stderr
    assert "ROWS 2" in res.stdout
    assert "READBACK written" in res.stdout


def test_the_deny_list_names_the_live_targets():
    """A hard-coded list that drifts from where the files actually are is theatre."""
    named = {os.path.normcase(p) for p in deny_paths()}
    assert os.path.normcase(str(store.db_path())) in named
    assert any(p.endswith(os.path.normcase(".env")) for p in named)
