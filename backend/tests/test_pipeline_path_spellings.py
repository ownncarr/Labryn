"""Every spelling of a read and a write, not the one the last report used.

Why this file exists
--------------------
The guard that decides whether a step writes the run's input file, and the guard
that decides whether a step reads a file nobody produced this run, were both
built to see ONE shape: a path that is a positional string constant in the call.
`tests/test_pipeline_staleness.py` parametrises over thirteen cases and every one
of them is that shape, so the whole keyword-and-indirect half of both guards was
undefended — and it did not merely fail to be tested, it was already broken:
`_code_written_paths("df.to_csv(path_or_buf='a.csv')")` returned `set()`, which
is exactly what a mutant that guts the function returns. Measured over HTTP
against the promotion route, fifteen ordinary rewordings of a write to the
dataset promoted `201`, ran `complete`, reported
`"droppedStepCount": 0, "Every step of the investigation is in this pipeline."`
and destroyed the run's new input file (31,341 bytes -> 42,147, sha
`5b1ebb3c` -> `46c4a027`).

So the tables below are the enumeration, not the symptoms: keyword arguments for
every writer and reader, a name bound earlier in the function, f-strings,
`os.path.join`, `Path(...) / name`, `%`-format, `.format()`, attribute chains,
`with open(...) as f`, `np.save`, `to_parquet/to_json/to_excel/to_pickle`,
`joblib.dump`, `pickle.dump`, `shutil.copy`, `os.replace` and the csv writer.

A mutation that empties `_code_written_paths` or `_code_read_paths` — or that
narrows either back to positional constants — has to survive every row here.
"""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import store
from app.api.pipelines import router as pipelines_router
from app.engines.pipeline_engine import (
    PipelineEngine,
    PipelineError,
    _code_read_paths,
    _code_written_paths,
    _scan_code,
)

pytestmark = pytest.mark.slow


@pytest.fixture()
def project(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    store.upsert_project("projspell", name="spell")
    for sub in ("data", "archive", "out", "models"):
        (temp_workspace / "projspell" / sub).mkdir(parents=True, exist_ok=True)
    return "projspell"


def _csv(temp_workspace, project, rel, rows):
    path = temp_workspace / project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("id,amount\n" + "".join(f"{i},{i * 2}\n" for i in range(rows)),
                    encoding="utf-8")
    return path


def _code(code, thought="step"):
    return {"tool": "run_python", "ok": True, "thought": thought, "args": {"code": code}}


# ======================================================================
# WRITES — every spelling of "this step writes the run's dataset"
# ======================================================================
WRITE_SPELLINGS = {
    "positional": "df.to_csv('data/churn.csv', index=False)",
    "keyword_path_or_buf": "df.to_csv(path_or_buf='data/churn.csv', index=False)",
    "name_bound_earlier": "p = 'data/churn.csv'\ndf.to_csv(p, index=False)",
    "name_bound_twice_same": "p = 'data/churn.csv'\np = 'data/churn.csv'\ndf.to_csv(p)",
    "open_keyword": "open(file='data/churn.csv', mode='w').write('x')",
    "open_positional_mode_kw": "open('data/churn.csv', mode='w').write('x')",
    "with_open": "with open('data/churn.csv', 'w') as f:\n    f.write('x')",
    "with_open_keyword": "with open(file='data/churn.csv', mode='w') as f:\n    f.write('x')",
    "with_open_append": "with open('data/churn.csv', 'a') as f:\n    f.write('x')",
    "with_open_update": "with open('data/churn.csv', 'r+') as f:\n    f.write('x')",
    "pathlib_write_text": "import pathlib\npathlib.Path('data/churn.csv').write_text('x')",
    "pathlib_write_bytes": "from pathlib import Path\nPath('data/churn.csv').write_bytes(b'x')",
    "pathlib_open_w": "from pathlib import Path\nPath('data/churn.csv').open('w').write('x')",
    "pathlib_bound_name": "from pathlib import Path\nP = Path('data/churn.csv')\nP.write_text('x')",
    "pathlib_joinpath": "from pathlib import Path\nPath('data').joinpath('churn.csv').write_text('x')",
    "path_division": "from pathlib import Path\ndf.to_csv(Path('data') / 'churn.csv')",
    "fstring": "d = 'data'\ndf.to_csv(f'{d}/churn.csv', index=False)",
    "os_path_join": "import os\ndf.to_csv(os.path.join('data', 'churn.csv'))",
    "percent_format": "n = 'churn'\ndf.to_csv('data/%s.csv' % n)",
    "str_format": "n = 'churn'\ndf.to_csv('data/{}.csv'.format(n))",
    "str_format_kw": "df.to_csv('data/{n}.csv'.format(n='churn'))",
    "concatenation": "df.to_csv('data/' + 'churn.csv')",
    "to_parquet_kw": "df.to_parquet(path='data/churn.csv')",
    "to_json_kw": "df.to_json(path_or_buf='data/churn.csv')",
    "to_excel_kw": "df.to_excel(excel_writer='data/churn.csv')",
    "to_pickle_kw": "df.to_pickle(path='data/churn.csv')",
    "to_hdf_kw": "df.to_hdf(path_or_buf='data/churn.csv', key='k')",
    "np_save_kw": "import numpy as np\nnp.save(file='data/churn.csv', arr=df.values)",
    "np_savetxt": "import numpy as np\nnp.savetxt('data/churn.csv', df.values)",
    "joblib_dump_kw": "import joblib\njoblib.dump(df, filename='data/churn.csv')",
    "joblib_dump_positional": "import joblib\njoblib.dump(df, 'data/churn.csv')",
    "pickle_dump_via_open": ("import pickle\nwith open('data/churn.csv', 'wb') as f:\n"
                             "    pickle.dump(df, f)"),
    "csv_writer": ("import csv\nwith open('data/churn.csv', 'w', newline='') as f:\n"
                   "    csv.writer(f).writerow(['x'])"),
    "shutil_copy": "import shutil\nshutil.copy('out/tmp.csv', 'data/churn.csv')",
    "shutil_move_kw": "import shutil\nshutil.move('out/tmp.csv', dst='data/churn.csv')",
    # The DESTINATION is the write; a keyword scan that took the first
    # recognised name would record the source and let this through.
    "shutil_copy_src_dst": ("import shutil\n"
                            "shutil.copy(src='out/tmp.csv', dst='data/churn.csv')"),
    "os_replace": "import os\nos.replace('out/tmp.csv', 'data/churn.csv')",
    "os_rename": "import os\nos.rename('out/tmp.csv', 'data/churn.csv')",
    "savefig": "import matplotlib.pyplot as plt\nplt.savefig(fname='data/churn.csv')",
}


@pytest.mark.parametrize("name,source", sorted(WRITE_SPELLINGS.items()))
def test_every_spelling_of_a_write_to_the_dataset_is_refused(
    project, temp_workspace, name, source
):
    """A replay cannot re-point a write, so a step that writes the input is refused.

    Fifteen of these promoted, ran `complete` and overwrote the new input file
    before the extraction below read keywords, bound names and receivers.
    """
    dataset = _csv(temp_workspace, project, "data/churn.csv", 900)
    with pytest.raises(PipelineError) as exc:
        PipelineEngine.from_agent_steps(
            project, name,
            [_code("import pandas as pd\n"
                   "df = pd.read_csv('data/churn.csv')\n" + source, "the write")],
            dataset_path=str(dataset),
        )
    assert "data/churn.csv" in str(exc.value)


@pytest.mark.parametrize("name,source", sorted(WRITE_SPELLINGS.items()))
def test_every_spelling_of_a_write_is_visible_to_the_extractor(name, source):
    """The unit half: the path is RESOLVED, not merely refused by luck."""
    assert "data/churn.csv" in _code_written_paths(source), name


# ======================================================================
# READS — `writes - reads` is only as good as the read half
# ======================================================================
READ_SPELLINGS = {
    "positional": "s = pd.read_csv('stage2.csv')",
    "keyword": "s = pd.read_csv(filepath_or_buffer='stage2.csv')",
    "read_table_kw": "s = pd.read_table(filepath_or_buffer='stage2.csv')",
    "read_parquet_kw": "s = pd.read_parquet(path='stage2.csv')",
    "read_json_kw": "s = pd.read_json(path_or_buf='stage2.csv')",
    "read_excel_kw": "s = pd.read_excel(io='stage2.csv')",
    "read_pickle_kw": "s = pd.read_pickle(filepath_or_buffer='stage2.csv')",
    "name_bound_earlier": "src = 'stage2.csv'\ns = pd.read_csv(src)",
    "fstring": "d = ''\ns = pd.read_csv(f'{d}stage2.csv')",
    "os_path_join": "import os\ns = pd.read_csv(os.path.join('.', 'stage2.csv'))",
    "path_division": "from pathlib import Path\ns = pd.read_csv(Path('.') / 'stage2.csv')",
    "percent_format": "n = 'stage2'\ns = pd.read_csv('%s.csv' % n)",
    "str_format": "n = 'stage2'\ns = pd.read_csv('{}.csv'.format(n))",
    "open_keyword": "s = open(file='stage2.csv').read()",
    "open_positional": "s = open('stage2.csv').read()",
    "open_mode_r": "s = open('stage2.csv', 'r').read()",
    "with_open": "with open('stage2.csv') as f:\n    s = f.read()",
    "pathlib_read_text": "from pathlib import Path\ns = Path('stage2.csv').read_text()",
    "pathlib_read_bytes": "from pathlib import Path\ns = Path('stage2.csv').read_bytes()",
    "pathlib_open": "from pathlib import Path\ns = Path('stage2.csv').open().read()",
    "np_load_kw": "import numpy as np\ns = np.load(file='stage2.csv')",
    "joblib_load": "import joblib\ns = joblib.load('stage2.csv')",
    "loadtxt": "import numpy as np\ns = np.loadtxt('stage2.csv')",
}


@pytest.mark.parametrize("name,source", sorted(READ_SPELLINGS.items()))
def test_a_read_of_a_file_no_step_produced_is_refused_in_every_spelling(
    project, temp_workspace, name, source
):
    """Reading a file this run did not produce is reading history — every spelling.

    This is the test the mutation report asked for: gut `_code_read_paths` and
    every row here has to keep failing, not one row that happens to be positional.
    """
    dataset = _csv(temp_workspace, project, "data/churn.csv", 900)
    _csv(temp_workspace, project, "stage2.csv", 999)     # LAST run's leftover
    with pytest.raises(PipelineError) as exc:
        PipelineEngine.from_agent_steps(
            project, name,
            [_code("import pandas as pd\n"
                   "df = pd.read_csv('data/churn.csv')\n" + source + "\nprint(len(df))\n",
                   "consume the intermediate")],
            dataset_path=str(dataset),
        )
    assert "stage2.csv" in str(exc.value)


@pytest.mark.parametrize("name,source", sorted(READ_SPELLINGS.items()))
def test_a_step_that_reads_back_what_it_writes_earns_no_exemption(
    project, temp_workspace, name, source
):
    """`writes - reads`, defeated by a read the extractor could not see.

    Measured over HTTP before the fix: promote 201, `droppedStepCount` 0, run
    `complete`, stdout `READ LAST RUN STAGE2 ROWS 999` — 999 being the row count
    of a file planted before the run that no step of the pipeline produced.
    """
    dataset = _csv(temp_workspace, project, "data/churn.csv", 900)
    _csv(temp_workspace, project, "stage2.csv", 999)
    with pytest.raises(PipelineError) as exc:
        PipelineEngine.from_agent_steps(
            project, name,
            [_code("import pandas as pd\n" + source
                   + "\nprint('READ LAST RUN STAGE2 ROWS', len(s))\n"
                     "s.to_csv('stage2.csv', index=False)\n", "append to history")],
            dataset_path=str(dataset),
        )
    assert "stage2.csv" in str(exc.value)


@pytest.mark.parametrize("name,source", sorted(READ_SPELLINGS.items()))
def test_every_spelling_of_a_read_is_visible_to_the_extractor(name, source):
    assert "stage2.csv" in _code_read_paths(source), name


# ======================================================================
# The exact table the review printed as NOT TESTED
# ======================================================================
@pytest.mark.parametrize("code,writes,reads", [
    ("df.to_csv('a.csv')", {"a.csv"}, set()),
    ("df.to_csv(path_or_buf='a.csv')", {"a.csv"}, set()),
    ("df.to_parquet(path='a.parquet')", {"a.parquet"}, set()),
    ("open(file='a.csv', mode='w').write(t)", {"a.csv"}, set()),
    ("p = 'a.csv'\ndf.to_csv(p)", {"a.csv"}, set()),
    ("pathlib.Path('a.csv').write_text(t)", {"a.csv"}, set()),
    ("pathlib.Path('a.csv').write_bytes(b)", {"a.csv"}, set()),
    ("joblib.dump(model, filename='m.joblib')", {"m.joblib"}, set()),
    ("d = 'out'\ndf.to_csv(f'{d}/a.csv')", {"out/a.csv"}, set()),
    ("pd.read_csv('a.csv')", set(), {"a.csv"}),
    ("pd.read_csv(filepath_or_buffer='a.csv')", set(), {"a.csv"}),
    ("pd.read_parquet(path='a.parquet')", set(), {"a.parquet"}),
    ("open(file='a.csv').read()", set(), {"a.csv"}),
    # Still true, and still the reason this reads the tree and not the text.
    ("# df.to_csv('a.csv')", set(), set()),
    ('"""df.to_csv(\'a.csv\')"""', set(), set()),
    ("note = \"df.to_csv('a.csv')\"", set(), set()),
    ("this is not python(", set(), set()),
    # A path-shaped argument that is not a path stays out of both sets.
    ("df.to_csv('a.csv', sep=';', encoding='utf-8')", {"a.csv"}, set()),
    ("text.replace('a/b.csv', 'c/d.csv')", set(), set()),
    ("df.rename(columns={'a': 'b'})", set(), set()),
])
def test_the_forms_the_review_found_untested(code, writes, reads):
    assert _code_written_paths(code) == writes
    assert _code_read_paths(code) == reads


# ======================================================================
# "I could not tell" is not "there is nothing there"
# ======================================================================
def test_a_write_to_an_unresolvable_path_is_refused_not_ignored(project, temp_workspace):
    """An unknown destination might be the dataset; recording it as no write fails open."""
    dataset = _csv(temp_workspace, project, "data/churn.csv", 900)
    with pytest.raises(PipelineError) as exc:
        PipelineEngine.from_agent_steps(
            project, "unknown",
            [_code("import pandas as pd\n"
                   "df = pd.read_csv('data/churn.csv')\n"
                   "df.to_csv(destination_from_somewhere_else, index=False)\n", "opaque")],
            dataset_path=str(dataset),
        )
    assert "cannot resolve" in str(exc.value)


@pytest.mark.parametrize("source", [
    "import subprocess\nsubprocess.run(['cp', 'out/tmp.csv', 'data/churn.csv'])",
    "import subprocess\nsubprocess.check_call('copy out/tmp.csv data/churn.csv', shell=True)",
    "import os\nos.system('copy out/tmp.csv data/churn.csv')",
    "import duckdb\nduckdb.sql(\"copy t to 'data/churn.csv'\")",
])
def test_a_write_through_a_call_this_harness_cannot_read_is_refused(
    project, temp_workspace, source
):
    """`subprocess.run(['cp', 'a.csv', 'data/churn.csv'])` binds CLEANLY.

    The dataset path is a whole string literal in a list, so the binder rewrites
    it to the token and nothing objects — while every call table sees no write
    at all, because the writer is `cp`. The sandbox caps RAM and time; it does
    not stop generated code from shelling out.
    """
    dataset = _csv(temp_workspace, project, "data/churn.csv", 900)
    with pytest.raises(PipelineError) as exc:
        PipelineEngine.from_agent_steps(
            project, "opaque-write",
            [_code("import pandas as pd\n"
                   "df = pd.read_csv('data/churn.csv')\n" + source, "shell out")],
            dataset_path=str(dataset),
        )
    assert "cannot" in str(exc.value)


def test_an_ordinary_method_called_run_is_not_a_shell(project, temp_workspace):
    """Seeing more must not mean refusing more: `model.run(df)` is not `subprocess.run`."""
    dataset = _csv(temp_workspace, project, "data/churn.csv", 900)
    pipeline_id = PipelineEngine.from_agent_steps(
        project, "local-run",
        [_code("import pandas as pd\n"
               "df = pd.read_csv('data/churn.csv')\n"
               "result = df.describe()\n"
               "print('ROWS', len(df))\n", "describe")],
        dataset_path=str(dataset),
    )
    assert store.get_pipeline(pipeline_id)["steps"]


def test_a_file_handle_is_not_an_unresolvable_path(project, temp_workspace):
    """`with open(...) as f: json.dump(obj, f)` is the commonest write in Python."""
    dataset = _csv(temp_workspace, project, "data/churn.csv", 900)
    pipeline_id = PipelineEngine.from_agent_steps(
        project, "handle",
        [_code("import pandas as pd, json\n"
               "df = pd.read_csv('data/churn.csv')\n"
               "with open('out/summary.json', 'w') as f:\n"
               "    json.dump({'n': len(df)}, f)\n"
               "print('WROTE', len(df))\n", "summarise")],
        dataset_path=str(dataset),
    )
    assert store.get_pipeline(pipeline_id)["steps"]


def test_a_read_from_an_unresolvable_path_is_refused_not_ignored(project, temp_workspace):
    """A read this harness cannot identify cannot be checked against anything.

    It names no literal, so the mention scan sees nothing and the step promotes
    clean; on replay the name still resolves inside the same workspace, to
    whatever is there, and the run reports `complete`.
    """
    dataset = _csv(temp_workspace, project, "data/churn.csv", 900)
    with pytest.raises(PipelineError) as exc:
        PipelineEngine.from_agent_steps(
            project, "opaque",
            [_code("import pandas as pd\n"
                   "df = pd.read_csv('data/churn.csv')\n"
                   "old = pd.read_csv(archive_path_from_somewhere_else)\n"
                   "print('NOW', len(df), 'ARCHIVE', len(old))\n", "compare with history")],
            dataset_path=str(dataset),
        )
    assert "cannot resolve" in str(exc.value)


def test_an_unresolvable_read_forfeits_the_regeneration_exemption(project, temp_workspace):
    """A step whose reads cannot all be seen may be reading back what it writes."""
    scan = _scan_code("import pandas as pd\n"
                      "for p in paths:\n"
                      "    s = pd.read_csv(p)\n"
                      "s.to_csv('stage2.csv')\n")
    assert scan.unknown_read
    assert scan.writes == {"stage2.csv"}
    dataset = _csv(temp_workspace, project, "data/churn.csv", 900)
    _csv(temp_workspace, project, "stage2.csv", 999)
    with pytest.raises(PipelineError):
        PipelineEngine.from_agent_steps(
            project, "opaque-read",
            [_code("import pandas as pd\n"
                   "for p in paths:\n"
                   "    s = pd.read_csv(p)\n"
                   "s.to_csv('stage2.csv')\n"
                   "t = pd.read_csv('stage2.csv')\n", "opaque read")],
            dataset_path=str(dataset),
        )


def test_sandbox_dataset_path_is_a_bound_read_not_an_unknown_read():
    scan = _scan_code("import pandas as pd\n"
                      "frame = pd.read_csv(DATASET_PATH)\n")
    assert not scan.unknown_read
    assert scan.reads == {"${dataset}"}


def test_reassigning_sandbox_dataset_path_remains_unknown():
    scan = _scan_code("import pandas as pd\n"
                      "DATASET_PATH = choose_previous_file()\n"
                      "frame = pd.read_csv(DATASET_PATH)\n")
    assert scan.unknown_read


# ======================================================================
# The stale-read guard was a SUFFIX ALLOWLIST
# ======================================================================
@pytest.mark.parametrize("source,needle", [
    # pandas reads these transparently; none were in the suffix list.
    ("old = pd.read_csv('archive/last_month.gz')", "archive/last_month.gz"),
    ("old = pd.read_csv('archive/last_year.zip')", "archive/last_year.zip"),
    ("old = pd.read_csv('archive/last.bz2')", "archive/last.bz2"),
    ("old = pd.read_csv('archive/last.xz')", "archive/last.xz"),
    ("old = pd.read_feather('archive/last.arrow')", "archive/last.arrow"),
    ("old = pd.read_orc('archive/last.orc')", "archive/last.orc"),
    ("old = pd.read_csv('archive/last.dat')", "archive/last.dat"),
    ("old = pd.read_sas('archive/last.sas7bdat')", "archive/last.sas7bdat"),
    # …and these name no data file at all.
    ("import glob\nold = [pd.read_csv(p) for p in sorted(glob.glob('archive/*'))]",
     "archive/*"),
    ("import os\nold = os.listdir('archive')", "archive"),
    ("from pathlib import Path\nold = list(Path('archive').glob('*.csv'))",
     "archive/*.csv"),
    ("from pathlib import Path\nold = list(Path('archive').iterdir())", "archive"),
])
def test_reading_history_is_refused_whatever_the_file_is_called(
    project, temp_workspace, source, needle
):
    """`NOW 3600 ARCHIVE 99`, status `complete` — this year against a frozen file."""
    dataset = _csv(temp_workspace, project, "data/churn.csv", 900)
    with pytest.raises(PipelineError) as exc:
        PipelineEngine.from_agent_steps(
            project, "history",
            [_code("import pandas as pd\n"
                   "df = pd.read_csv('data/churn.csv')\n" + source
                   + "\nprint('NOW', len(df), 'ARCHIVE', len(old))\n", "compare with history")],
            dataset_path=str(dataset),
        )
    assert needle in str(exc.value)


@pytest.mark.parametrize("named", [
    "archive/last_month.gz", "archive/last_year.zip", "archive/last.bz2",
    "archive/last.arrow", "archive/last.dat", "archive/last.orc",
])
def test_a_compressed_history_file_merely_NAMED_is_refused_too(
    project, temp_workspace, named
):
    """The text scan is the backstop for a call this module has never heard of.

    It is a suffix allowlist, so `.gz`/`.zip`/`.bz2`/`.arrow`/`.dat`/`.orc` were
    invisible to it — and pandas reads all of them. This mirrors the shipped
    rule for `.csv` (`tests/test_pipeline_staleness.py`: a path merely named in
    the source is refused, because the harness cannot tell a plan from a
    comment).
    """
    dataset = _csv(temp_workspace, project, "data/churn.csv", 900)
    with pytest.raises(PipelineError) as exc:
        PipelineEngine.from_agent_steps(
            project, "named",
            [_code("import pandas as pd\n"
                   "df = pd.read_csv('data/churn.csv')\n"
                   f"note = 'next sprint compare against {named}'\n"
                   "print('ROWS', len(df))\n", "name a history file")],
            dataset_path=str(dataset),
        )
    assert named in str(exc.value)


# ======================================================================
# The other direction: a FALSE refusal is a defect too
# ======================================================================
def test_the_datasets_own_name_in_another_case_is_not_a_stale_read(project, temp_workspace):
    """`DATA/CHURN.CSV` is the same file on Windows; the binder used to disagree.

    The checker case-folds and the binder did not, so the step was refused with a
    message naming the user's own dataset as neither the dataset nor an output.
    """
    dataset = _csv(temp_workspace, project, "data/churn.csv", 900)
    pipeline_id = PipelineEngine.from_agent_steps(
        project, "shouting",
        [_code("import pandas as pd\n"
               "df = pd.read_csv('DATA/CHURN.CSV')\n"
               "print('ROWS', len(df))\n", "read the dataset, shouting")],
        dataset_path=str(dataset),
    )
    step = store.get_pipeline(pipeline_id)["steps"][0]
    assert step["bindings"] == ["DATASET"]      # rebound, not left pinned


def test_a_keyword_write_and_keyword_read_of_a_real_intermediate_still_promotes(
    project, temp_workspace
):
    """Seeing more must not mean refusing more: this pipeline is honest."""
    dataset = _csv(temp_workspace, project, "data/churn.csv", 900)
    _csv(temp_workspace, project, "stage2.csv", 999)     # leftover, legitimately replaced
    pipeline_id = PipelineEngine.from_agent_steps(
        project, "honest",
        [_code("import pandas as pd\n"
               "df = pd.read_csv('data/churn.csv')\n"
               "out = 'stage2.csv'\n"
               "df.head(10).to_csv(path_or_buf=out, index=False)\n"
               "print('STEP0 ROWS', len(df))\n", "make the intermediate"),
         _code("import pandas as pd\n"
               "s = pd.read_csv(filepath_or_buffer='stage2.csv')\n"
               "print('STAGE2 ROWS', len(s))\n", "read it back")],
        dataset_path=str(dataset),
    )
    assert len(store.get_pipeline(pipeline_id)["steps"]) == 2


# ======================================================================
# The declared ANSWER: a type check is not a value check
# ======================================================================
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_a_non_finite_answer_is_not_a_measurement(value):
    """`NaN` is a float, so the TYPE guard passed it through.

    Downstream that became `state: current, usable: true, value: null` — a
    signal published as good with no value in it. The whole suite used `0.78`,
    so this path had no coverage at all: the guard was never wrong, it was
    never asked. Same family as `_code_read_paths` being defended by one test
    that used the positional form.
    """
    from app.engines.pipeline_engine import _extract_output

    out = _extract_output({"r": value}, {"step": 1, "key": "r", "kind": "number"})
    assert out["ok"] is False
    assert "did not measure anything" in out["reason"]


@pytest.mark.parametrize("value,expected", [(0.78, 0.78), (0, 0.0), (-1, -1.0), (1e308, 1e308)])
def test_a_finite_answer_still_comes_through(value, expected):
    from app.engines.pipeline_engine import _extract_output

    out = _extract_output({"r": value}, {"step": 1, "key": "r", "kind": "number"})
    assert out == {"ok": True, "value": expected}


# ======================================================================
# The HTTP promoter's own drop
# ======================================================================
@pytest.fixture()
def client(temp_workspace, monkeypatch):
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    app = FastAPI()
    app.include_router(pipelines_router, prefix="/api")
    return TestClient(app)


LONG_SOURCE = (
    "import pandas as pd, json\n"
    "# real agent source is 1-3 KB; 400 characters is a small analysis step\n"
    "df = pd.read_csv('data/churn.csv')\n"
    "num = df.select_dtypes('number')\n"
    "r = float(num['id'].corr(num['amount']))\n"
    "payload = {'r': round(r, 6), 'n': int(len(df))}\n"
    "print('<<<LABRYNN_RESULT>>>')\n"
    "print(json.dumps(payload))\n"
    "print('<<<END>>>')\n"
    "print('CORRELATION', payload['r'], 'N', payload['n'])\n"
    "print('COLUMNS', sorted(map(str, df.columns)))\n"
    "print('MEAN AMOUNT', round(float(num['amount'].mean()), 4))\n"
    "print('DONE')\n"
)


def _persist(project, run_id, sources, snippet=True):
    """Seed steps in exactly the shape `_loop_step_record` writes, truncation included."""
    store.create_run(run_id, project, "objective")
    for i, (thought, code) in enumerate(sources):
        shown = code[:400] + "\u2026" if len(code) > 400 else code
        store.append_step(run_id, project, i, {
            "id": f"{run_id}-agent-{i}",
            "type": "EXECUTION",
            "title": "run_python",
            "description": thought,
            "codeSnippet": code if snippet else None,
            "agentAction": {"index": i, "thought": thought, "tool": "run_python",
                            "args": {"code": shown}, "ok": True},
        })


def test_a_step_too_long_to_persist_whole_is_promoted_from_its_full_copy(
    client, temp_workspace
):
    """400 characters is where display truncation starts, not where a step stops mattering.

    Three steps in, two stored, and the dropped one computed the answer — while
    the response said `droppedStepCount: 0` and "Every step of the investigation
    is in this pipeline." The full source is persisted beside the truncated copy
    as `codeSnippet`.
    """
    store.upsert_project("projtrunc", name="trunc")
    (temp_workspace / "projtrunc" / "data").mkdir(parents=True, exist_ok=True)
    _csv(temp_workspace, "projtrunc", "data/churn.csv", 900)
    assert len(LONG_SOURCE) > 400
    _persist("projtrunc", "run-t", [
        ("count the rows", "import pandas as pd\n"
                           "print('ROWS', len(pd.read_csv('data/churn.csv')))\n"),
        ("compute the correlation", LONG_SOURCE),
    ])
    created = client.post("/api/projects/projtrunc/pipelines",
                          json={"name": "t", "runId": "run-t",
                                "datasetPath": "data/churn.csv"})
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["stepCount"] == 2
    assert body["droppedStepCount"] == 0


def test_a_step_that_really_cannot_be_recovered_is_REPORTED_not_logged(
    client, temp_workspace
):
    """The drop happened before the reporter ran, so it could never be reported."""
    store.upsert_project("projtrunc2", name="trunc2")
    (temp_workspace / "projtrunc2" / "data").mkdir(parents=True, exist_ok=True)
    _csv(temp_workspace, "projtrunc2", "data/churn.csv", 900)
    _persist("projtrunc2", "run-t2", [
        ("count the rows", "import pandas as pd\n"
                           "print('ROWS', len(pd.read_csv('data/churn.csv')))\n"),
        ("compute the correlation", LONG_SOURCE),
    ], snippet=False)
    body = client.post("/api/projects/projtrunc2/pipelines",
                       json={"name": "t", "runId": "run-t2",
                             "datasetPath": "data/churn.csv"}).json()
    assert body["stepCount"] == 1
    assert body["droppedStepCount"] == 1
    assert "truncated" in body["droppedSteps"][0]
    assert "NOT in this pipeline" in body["completeness"]
    # …and the same sentence is on the stored record, not only in the response.
    assert client.get(f"/api/pipelines/{body['pipelineId']}").json()["droppedStepCount"] == 1


def test_an_impossible_output_path_is_a_400_not_a_500(project, temp_workspace):
    """`outputPath` is untrusted input; every other bad value answers with a sentence.

    A 300-character basename escaped `_write_predictions` as an unhandled
    OSError and reached the caller as "The harness could not complete that
    request." — a 500 for a caller error, on the one parameter a caller controls.
    """
    from fastapi import HTTPException

    from app.api.pipelines import _write_predictions

    dataset = _csv(temp_workspace, project, "data/score.csv", 20)
    with pytest.raises(HTTPException) as exc:
        _write_predictions(project, "data/" + "a" * 300 + ".csv", str(dataset),
                           list(range(20)), {"target": "amount"})
    assert exc.value.status_code == 400
    assert "shorter name" in str(exc.value.detail)


@pytest.mark.parametrize("output_path", [
    "data/score.csv:zone",          # an NTFS alternate data stream on the input
    "data/preds.csv:hidden",
    "data/sub:stream/preds.csv",
])
def test_an_alternate_data_stream_is_refused(project, temp_workspace, output_path):
    """Bytes no route can list are not "written"; they are lost.

    `data/victim.csv:zone` returned 200 and wrote 13,932 bytes of predictions
    into a stream on the user's own file: `exists()` is False for the stream
    name so the overwrite guard did not apply, and
    `GET /api/workspace/{id}/files` cannot see it.
    """
    from fastapi import HTTPException

    from app.api.pipelines import _write_predictions

    dataset = _csv(temp_workspace, project, "data/score.csv", 20)
    before = dataset.read_bytes()
    with pytest.raises(HTTPException) as exc:
        _write_predictions(project, output_path, str(dataset),
                           list(range(20)), {"target": "amount"})
    assert exc.value.status_code == 400
    assert dataset.read_bytes() == before
    assert not list((temp_workspace / "projads" / "out").glob("*")) \
        if (temp_workspace / "projads" / "out").exists() else True


@pytest.mark.parametrize("output_path,code", [
    ("scripts/adv6.py", 403),        # pipeline internals, not downloadable
    ("scripts/preds.csv", 403),
    ("preds.csv", 403),              # a bare name is in no folder
    ("workspace/preds.csv", 403),
    ("reports/preds.py", 400),       # downloadable AND a script: that is an export
])
def test_predictions_may_only_be_written_where_the_user_can_download_them(
    project, temp_workspace, output_path, code
):
    """The read side already applies this rule; the write side never did.

    `{"outputPath": "scripts/adv6.py"}` returned 200 and wrote into the
    pipeline-internals folder of a project the caller does not own. Predictions
    are the user's data, so anywhere they cannot download from is both a hole
    and a file they cannot get back.
    """
    from fastapi import HTTPException

    from app.api.pipelines import _write_predictions

    dataset = _csv(temp_workspace, project, "data/score.csv", 20)
    with pytest.raises(HTTPException) as exc:
        _write_predictions(project, output_path, str(dataset),
                           list(range(20)), {"target": "amount"})
    assert exc.value.status_code == code
    assert not (temp_workspace / project / output_path).exists()


def test_writing_predictions_requires_naming_the_workspace(client, temp_workspace):
    """A model id is not a statement about which workspace you meant to write into."""
    store.upsert_project("projowner", name="owner")
    (temp_workspace / "projowner" / "data").mkdir(parents=True, exist_ok=True)
    _csv(temp_workspace, "projowner", "data/score.csv", 20)
    artifact = temp_workspace / "projowner" / "models" / "m.joblib"
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_bytes(b"not a real bundle")
    store.create_run("run-x", "projowner", "score me")
    store.save_models("run-x", "projowner", [{"id": "exp-01", "name": "m",
                                              "artifactPath": str(artifact)}])
    model_id = store.scoped_model_id("projowner", "exp-01")

    for body in ({"datasetPath": "data/score.csv", "outputPath": "data/preds.csv"},
                 {"datasetPath": "data/score.csv", "outputPath": "data/preds.csv",
                  "projectId": "some-other-project"}):
        response = client.post(f"/api/saved-models/{model_id}/score", json=body)
        assert response.status_code == 409, response.text
        assert "saved pipelines" in response.json()["detail"]
    assert not (temp_workspace / "projowner" / "data" / "preds.csv").exists()


def test_scoring_never_replaces_a_file_that_is_already_there(project, temp_workspace):
    """And by exclusive create, so two concurrent scores cannot both pass the check."""
    from fastapi import HTTPException

    from app.api.pipelines import _write_predictions

    dataset = _csv(temp_workspace, project, "data/score.csv", 20)
    written = _write_predictions(project, "data/preds.csv", str(dataset),
                                 list(range(20)), {"target": "amount"})
    first = open(written, "rb").read()
    with pytest.raises(HTTPException) as exc:
        _write_predictions(project, "data/preds.csv", str(dataset),
                           list(range(20)), {"target": "amount"})
    assert exc.value.status_code == 409
    assert open(written, "rb").read() == first
