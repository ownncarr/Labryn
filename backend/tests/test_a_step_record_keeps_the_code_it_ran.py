"""A step's record must hold the code that step actually ran.

MEASURED on the live corpus (274 projects / 291 runs / 426 steps), reading
`steps.payload -> agentAction.args` directly:

    run_python steps with a `code` argument      69
    ... ending in the truncation ellipsis        54   (78%)
    length histogram, 100-char buckets   100:13  200:1  300:1  400:54

Flat against the cap. Seventy-eight per cent of every piece of analysis code
this system has ever run is unreproducible from `agentAction.args`, which is
the only thing `handoff`, `run_ledger`, `partial_report` and a replay read.

The TRUE lengths are recoverable, from the `codeSnippet` column that only
`api/pipelines.py` knows about: n=69, median 807, mean 876, p90 1,614, max
4,949, and exactly ONE over 4,000. So the ceiling here keeps 68 of 69 scripts
whole, and costs 35,357 characters across the whole corpus -- 0.17% of the
database.

The codebase already knew twice. `_promote_to_pipeline` passes `s.args` instead
of `s.to_dict()` because "a pipeline saved from truncated source is a pipeline
of syntax errors", and `api/pipelines._agent_step` recovers the source from
`codeSnippet` because "real agent source is 1-3 KB". Two compensators, one for
each consumer that noticed; every other reader kept the 400 characters.

THE TWO DOMAINS share no vocabulary and neither appears in `ledgers/` or
`backend/tests/` (checked with `grep -riw`).
"""

from __future__ import annotations

import pytest

from app.engines.agent_loop import Step, _ARG_CEILING

#: The REAL fixture, imported rather than rebuilt: a local copy that omitted
#: the workspace block would pin a ceiling on a prompt no run ever pays for.
from tests.test_prompt_compression import (  # noqa: F401
    ALPHA_RUN_CEILING,
    alpha_reachable,
)


# ------------------------------------------------------------ the two domains
def _grain_storage_script(repeats: int) -> str:
    """Moisture against spoilage in a grain store, padded to a chosen length."""
    body = "\n".join(
        f"batch_{i} = rows[rows.granary_id == {i}].granary_moisture_pct.mean()"
        for i in range(repeats)
    )
    return (
        "import pandas as pd\n"
        "rows = pd.read_csv('store.csv')\n"
        "adjusted = rows.assign(dry=rows.thresher_hours > 0)\n"
        f"{body}\n"
        "print(adjusted.groupby('granary_loss_flag').granary_moisture_pct.mean())\n"
    )


def _lobster_fishery_script(repeats: int) -> str:
    """Soak time against landings in a creel fishery, padded the same way."""
    body = "\n".join(
        f"pot_{i} = hauls[hauls.creel_id == {i}].lobster_landed_kg.sum()"
        for i in range(repeats)
    )
    return (
        "import pandas as pd\n"
        "hauls = pd.read_csv('hauls.csv')\n"
        "kept = hauls[~hauls.berried]\n"
        f"{body}\n"
        "print(kept.groupby('creel_immersion_hours').lobster_landed_kg.median())\n"
    )


DOMAINS = {
    "grain_storage": _grain_storage_script,
    "lobster_fishery": _lobster_fishery_script,
}


def _script(domain: str, *, at_least: int) -> str:
    """A runnable-looking script of at least `at_least` characters."""
    build = DOMAINS[domain]
    repeats = 1
    while len(build(repeats)) < at_least:
        repeats *= 2
    return build(repeats)


def _step(domain: str, *, at_least: int) -> tuple[Step, str]:
    code = _script(domain, at_least=at_least)
    return Step(index=0, thought="measure it", tool="run_python",
                args={"code": code}, observation="done", ok=True, duration_sec=0.1), code


# ------------------------------------------------------- what the record keeps
@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_a_persisted_step_keeps_the_whole_script_it_ran(domain):
    """The old cap cut this in the middle of a line. THE CODE IS THE READING.

    `2062b0a` is the precedent: a character cap that dropped the very thing the
    record existed for, fixed by keeping the reading and clipping the bulk. A
    step's bulk is its observation; its reading is the source.
    """
    step, code = _step(domain, at_least=1_400)
    assert 400 < len(code) < _ARG_CEILING

    written = step.to_dict()["args"]["code"]

    assert written == code, "the record does not hold the script that ran"
    assert not written.endswith("…")
    # The specific loss the old cap caused: the last statement -- the one that
    # printed the result -- was never on the record at all.
    assert written.splitlines()[-1] == code.splitlines()[-1]


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_a_script_past_the_ceiling_is_still_clipped_and_still_says_so(domain):
    """Raised, not removed. A record that stops mid-source without saying it
    stopped is the defect; the length never was."""
    step, code = _step(domain, at_least=_ARG_CEILING + 1)
    assert len(code) > _ARG_CEILING

    written = step.to_dict()["args"]["code"]

    assert written.endswith("…"), "a clipped record must admit it is clipped"
    assert written[:-1] == code[:_ARG_CEILING]


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_a_short_argument_is_untouched(domain):
    """Nothing about the raise may change a step that was never near the cap --
    which is 13 of the 69 measured `run_python` steps and every path, column and
    regex argument in the corpus."""
    step = Step(index=0, thought="look", tool="profile_dataset",
                args={"path": "granary.csv" if domain == "grain_storage" else "creel.csv"},
                observation="ok", ok=True, duration_sec=0.1)
    assert step.to_dict()["args"] == step.args


# ------------------------------------------- the two consumers, one source now
@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_the_persisted_row_carries_the_same_source_the_promoter_gets(domain):
    """The bypass and the record must no longer disagree.

    `_promote_to_pipeline` reads `s.args` and the persisted row reads
    `s.to_dict()`. One of those was given the whole script and the other 400
    characters, which is the entire defect: the same step was reproducible
    down one path and a syntax error down the other.
    """
    from app import store

    step, code = _step(domain, at_least=1_400)
    record = store.agent_step_record("run-1", step, "proj-1", object(), set())

    promoted = step.args["code"]
    persisted = record["agentAction"]["args"]["code"]

    assert persisted == promoted == code


@pytest.mark.parametrize("domain", sorted(DOMAINS))
def test_the_widened_record_still_reaches_no_client(domain):
    """The raise must not widen the browser's surface by one byte.

    `client_step` strips `_CODE_ARG_KEYS` from both step shapes and
    `projects.redact_step` allow-lists the investigation fields, which have no
    `agentAction` at all. Asserted rather than assumed, because a deny-list is
    exactly how `agentAction.args.code` leaked the first time.
    """
    from app import store
    from app.api.projects import redact_step
    from app.api.workflows import client_step

    step, code = _step(domain, at_least=1_400)
    record = store.agent_step_record("run-1", step, "proj-1", object(), set())
    marker = code.splitlines()[-1]

    for served in (client_step(record), redact_step(record)):
        assert marker not in str(served), "the widened source reached a client"
        assert code[:400] not in str(served)


# --------------------------------------------------------------- the budget
def test_no_prompt_pays_for_the_widened_record(tmp_path, monkeypatch):
    """`Step.to_dict` must not be on the model's path -- the safety check the
    whole change rests on, pinned by EXECUTION rather than by a grep.

    If any part of composing a turn called it, this raises. A grep goes stale
    the day someone adds a caller; this does not.
    """
    from app.config import settings
    from app.engines.agent_loop import AgentLoop
    from app.engines.llm import CompletionResult

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)

    def _forbidden(self):  # pragma: no cover - the failure IS the assertion
        raise AssertionError("Step.to_dict reached the prompt path")

    monkeypatch.setattr(Step, "to_dict", _forbidden)

    seen: list[str] = []

    class _Records:
        def complete(self, *a, **k):
            seen.append(" ".join(str(x) for x in a) + " " + str(k))
            return CompletionResult(
                ok=True, source="model",
                data={"thought": "look", "tool": "list_files", "path": "."},
            )

    loop = AgentLoop("proj-ceiling")
    loop.llm = _Records()
    grain, grain_code = _step("grain_storage", at_least=1_400)
    lobster, lobster_code = _step("lobster_fishery", at_least=1_400)
    loop._steps_so_far = [grain, lobster]

    action = loop._next_action("why does the stock spoil", None, [])

    assert action and action["tool"] == "list_files"
    prompt = "\n".join(seen)
    for code in (grain_code, lobster_code):
        assert code.splitlines()[-1] not in prompt, "the widened source entered the prompt"


def test_the_alpha_preamble_is_unmoved(alpha_reachable):
    """+0 tokens, asserted as EQUALITY. Headroom under the ceiling is 36."""
    from app.engines import agent_loop

    measured = agent_loop.preamble_tokens(alpha_reachable)
    assert measured == 9254, f"the alpha preamble moved to {measured}"
    assert measured <= ALPHA_RUN_CEILING
