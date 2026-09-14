# BLADE

[BLADE](https://github.com/behavioral-data/BLADE) scores a data analysis the way a
reviewer would: not "is the number right" but *which variables did you choose, how
did you derive them, what did you fit*. It is the second benchmark corridor
alongside DABstep, and it exists because DABstep only ever walks one path — a
single tabular file and a handful of grounded analysis tools. Every defect found
on the first day of BLADE lived outside that path.

## Install (Windows)

`blade-bench` pins `pandas==1.5.3`, which has no wheel for Python 3.12+.

```
uv python install 3.11
cd /c/bladework && uv venv --python 3.11
./.venv/Scripts/pip install blade-bench
```

### Five patches it needs on Windows

All are in `C:/bladework/.venv/Lib/site-packages/blade_bench/`. **They are not
in any repo** — a fresh install needs them applied again. Upstream is POSIX-only
in these five places.

| File | Problem | Fix |
|---|---|---|
| `nb/nb_executor.py` | Windows paths are interpolated into generated Python source, where `C:\Users` is an invalid `\U` escape and `\b`/`\r` become control characters | a `_posix()` helper at the two `.format()` sites |
| `utils.py` | `signal.SIGALRM` does not exist on Windows | guard the alarm with `hasattr(signal, "SIGALRM")` |
| `eval/datamodel/run.py` | `set.union(*[])` raises when a category matched nothing — which is the common case | `set().union(*[])`, 8 sites |
| `eval/evaluator.py` | result JSON written in cp1252, dies on the emoji in its own output | `encoding="utf-8"`, 3 sites |
| `llms/textgen_openai.py` | `OpenAI()` ignored `config.api_base` | pass `base_url=self.config.api_base` |

The last one is what lets the judge LLM run on OpenRouter instead of needing a
separate OpenAI key. `score.py` points `LLM_CONFIG_PATH` at `llm_config.yml`
here, which routes `provider: openai` to OpenRouter.

## Datasets

`fertility` is **held out** — it ships no annotations and can never be scored.
The 12 scorable ones:

    affairs  amtl  boxes  caschools  crofoot  fish
    hurricane  mortgage  panda_nuts  reading  soccer  teachingratings

## Running one

```
cd backend
./.venv/Scripts/python.exe scripts/blade/run_task.py reading 25
./.venv/Scripts/python.exe scripts/blade/make_submission.py <run.json> <submission.json>
cd /c/bladework && ./.venv/Scripts/python.exe score.py <submission.json> <out_dir>
```

`run_task.py` stages the benchmark's own `data.csv` and turns its `info.json`
field descriptions into a codebook — the same material BLADE gives its own
baseline agents, nothing task-specific added. It wipes nothing: **clear
`workspace/blade-<name>/` between runs** or the previous run's state and derived
files carry over and the measurement is not clean.

`make_submission.py` is pure translation. It reads the analysis off the run with
`app.engines.analysis_spec` and reshapes it into BLADE's keys. Anything the spec
could not recover is printed as a gap rather than filled in.

## Reading the score

**The denominators are not targets.** `reading` has 18 conceptual-variable specs:
2 rival DVs, 1 IV, and 15 controls — the union of every defensible choice across
several expert annotators, including mutually exclusive ones (`education` /
`binary education` / `education one-hot` are three spellings of one control). A
single analysis picks one DV, one IV and some controls, so it cannot match 18.

BLADE's own config defaults to `num_runs: 10` with diversity metrics: the
intended measurement is how much of the decision space an agent covers **across
runs**. Scoring one run against the union understates it.

Of the 23 transform specs, 22 exist to build the control variables (5 `device_*`
one-hots, 7 `edu_*` one-hots plus recodes, `english_native`, `reading_speed`...).
So "no controls" and "0/23 transforms" are one finding, not two.
