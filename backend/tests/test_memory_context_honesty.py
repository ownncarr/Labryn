"""Blocks that must not lie about what they left out — and a key that must not
throw away a non-English user's facts.

Every test here reproduces a defect measured on the running product in cycle 4.
"""
from __future__ import annotations

import uuid

import pytest

from app import store
from app.engines import context, memory, run_ledger
from app.engines.llm.budget import estimate_tokens


@pytest.fixture()
def project(monkeypatch, temp_workspace):
    # `LABRYNN_DB` is read by NOTHING: `store.db_path()` derives the path from
    # `settings.WORKSPACE_ROOT`, so this fixture had no isolation at all and every
    # run of this file wrote into the REAL database. Measured: 1,090 of the 1,523
    # junk project rows in the shipped database came from this file and
    # test_program_claim_key.py, which made `GET /api/projects` a 1.5MB response
    # and starved the welcome page's shelves until they reported a timeout.
    # `temp_workspace` patches WORKSPACE_ROOT, which is what db_path() actually reads.
    monkeypatch.setattr(store, "_INITIALISED", False)
    store.init_db()
    pid = f"proj-mem-honesty-{uuid.uuid4().hex[:8]}"
    store.upsert_project(pid, name="m", objective="o")
    return pid


# --------------------------------------------------------------- the fact key
#: One statement per script, none of which contains a single ASCII letter or
#: digit. `[^a-z0-9 ]+` deleted every character of every one of them.
NON_LATIN = {
    "devanagari": ["हमेशा प्रभाव का आकार दो", "कभी सिर्फ पी वैल्यू मत दो",
                   "ग्राफ़ हमेशा रंगीन बनाओ"],
    "cyrillic": ["всегда показывай размер эффекта", "никогда не давай голое пи",
                 "графики должны быть цветными"],
    "chinese": ["总是给出效应量", "不要只给出显著性", "图表要有颜色"],
    "arabic": ["أعطني دائما حجم الأثر", "لا تعطني قيمة احتمالية فقط",
               "اجعل الرسوم ملونة"],
    "greek": ["δώσε πάντα μέγεθος επίδρασης", "ποτέ μόνο τιμή πι",
              "τα γραφήματα με χρώμα"],
    "hebrew": ["תמיד תן גודל אפקט", "לעולם לא רק ערך פי", "גרפים בצבע"],
    "korean": ["항상 효과 크기를 줘", "피값만 주지 마", "그래프는 색으로"],
    "emoji": ["📊 📈 🔴", "📉 ❌ 🟡", "🧮 ✅ 🔵"],
}


@pytest.mark.parametrize("script", sorted(NON_LATIN))
def test_a_non_latin_user_can_store_more_than_one_fact_per_kind(project, script):
    """`_key` normalised with `[^a-z0-9 ]+`, which deletes every non-ASCII
    character. A statement written wholly in any of these scripts collapsed to
    the empty string, so every fact of one kind collided on `"preference::"` and
    `record` dropped it as "restating something already held".

    Measured on the production path: two of three Hindi preferences discarded,
    silently, in the module whose docstring celebrates having removed exactly
    this failure.
    """
    statements = NON_LATIN[script]
    keys = {memory._key("preference", s) for s in statements}
    assert len(keys) == 3, f"{script}: {keys}"
    assert "" not in {k.split("::", 1)[1] for k in keys}

    mem = memory.record(project, [{"kind": "preference", "statement": s} for s in statements])
    assert [f.statement for f in mem.live] == statements


def test_restating_the_same_thing_is_still_not_a_new_fact(project):
    """The other side of the same gate: de-duplication must still work, in every
    script, or the fix has traded a silent drop for a silent duplicate."""
    for script, statements in NON_LATIN.items():
        pid = f"{project}-{script}"
        store.upsert_project(pid, name=script, objective="o")
        rows = [{"kind": "preference", "statement": s} for s in statements]
        memory.record(pid, rows)
        memory.record(pid, rows)                       # verbatim
        memory.record(pid, [{"kind": "preference",
                             "statement": f"  {s.upper()}  "} for s in statements])
        assert len(memory.load(pid).live) == 3, script


# ------------------------------------------------------ the double memory cap
def test_the_memory_block_is_capped_once_not_twice(project):
    """`memory.render_block` capped at `available // 4` = 6,375;
    `context.build` then capped the same block at `budget_tokens // 4` = 5,844 —
    a quarter of two DIFFERENT bases, the exact "two formulas over one number"
    shape the previous fix claimed to have eliminated.

    The second cap always bit, and `_clip_tokens` keeps lines from the TOP, so
    it dropped the newest facts AND this module's own truthful omission line:
    5,000 stored facts were reported to the user as "you've stored 315
    preferences … 10 didn't fit".
    """
    assert memory.default_block_budget() == max(400, context.default_budget_tokens() // 4)

    memory.record(project, [{"kind": "preference", "statement": f"cohort {i} is separate"}
                            for i in range(600)])
    block = memory.render_block(memory.load(project))
    assert "OLDER statement(s) they made are not shown" in block

    ctx = context.build([{"role": "user", "content": "hi"}], memory_block=block)
    assert ctx.memory_block == block, "the assembled block was clipped a second time"
    assert "memory" not in ctx.trimmed_blocks


def test_a_second_clip_can_never_delete_a_blocks_own_omission_notice(project):
    """Belt and braces on the same defect: even when a caller hands
    `context.build` a budget the block was NOT rendered against, the producer's
    own count — the only place the real number lives — must survive.

    `_clip_tokens` counts LINES it dropped and knows nothing about the 300 facts
    the producer left out, so losing that line turns "305 of your 600 statements
    are not shown" into "20 lines did not fit".
    """
    memory.record(project, [{"kind": "preference", "statement": f"cohort {i} is separate"}
                            for i in range(600)])
    block = memory.render_block(memory.load(project))
    notice = block.splitlines()[-1]
    assert "OLDER statement(s)" in notice

    ctx = context.build([{"role": "user", "content": "hi"}],
                        memory_block=block, budget_tokens=4_000)
    assert "memory" in ctx.trimmed_blocks
    assert notice in ctx.memory_block, "the truthful omission line was dropped"
    assert "did not fit the context budget" in ctx.memory_block


def test_the_clip_still_says_what_it_dropped_for_a_block_with_no_notice(project):
    """The generic path is unchanged: a block that never truncated itself still
    gets the line-count notice and nothing else."""
    plain = "\n".join(f"  - finding {i}" for i in range(500))
    clipped, was_cut = context._clip_tokens(plain, 200)
    assert was_cut
    assert "more line(s) here did not fit" in clipped
    assert estimate_tokens(clipped) <= 400


# ---------------------------------------------------------- run status counts
PLAN = {"steps": [{"action": a, "purpose": a} for a in
                  ["profile_dataset", "screen_leakage", "rank_signals",
                   "test_hypothesis", "test_hypothesis", "train_model"]]}


def test_the_step_count_the_user_is_told_is_the_number_of_steps_that_ran(project):
    """`build_ledger` creates one task per EXECUTED step and one per PLAN step,
    and `counts` summed both lists. With 6 planned steps and 2 executed,
    `render_run_status` printed "steps executed: 4 done" — and the model added
    4 done + 4 skipped and told the user "4 of the 8 planned steps". The truth
    was 2 of 6. Both figures wrong, in the block built to stop wrong statements
    about runs.
    """
    rid = f"{project}-run"
    store.create_run(rid, project, "find churn drivers")
    store.save_plan(project, PLAN, plan_id=f"{project}-plan", run_id=rid)
    for i in range(2):
        store.append_step(rid, project, i, {
            "id": f"{rid}-s{i}", "seq": i, "type": "ACTION",
            "title": "test_hypothesis", "agentAction": {"tool": "test_hypothesis"}})
    store.finish_run(rid, "interrupted")

    led = run_ledger.build_ledger(project)
    assert len(led["executed"]) == 2
    assert len(led["planned"]) == 6
    assert led["counts"]["done"] == 2, led["counts"]
    assert led["counts"]["executed"] == 2
    assert led["counts"]["planned"] == 6
    assert led["counts"]["skipped"] == 4

    rendered = run_ledger.render_run_status(project)
    assert "2 in total" in rendered
    assert "2 done" in rendered
    assert "the plan filed 6 step(s); 4 of them were never executed" in rendered
    assert " 4 done" not in rendered and " 8 " not in rendered


def test_the_departure_set_is_the_agent_loops_own_grounding_set(project):
    """`MEASURING_ACTIONS` claimed to "mirror the agent loop's grounding set"
    and had drifted: it added `run_python` (which `_GROUNDING_TOOLS`
    deliberately excludes — "running a script is not by itself a measurement")
    and dropped `test_precedence` and `transform_data`, so `counts.unplanned`
    under-reported plan departures. There is one set now, not two."""
    from app.engines.agent_loop import _GROUNDING_TOOLS

    assert run_ledger._measuring_actions() == frozenset(_GROUNDING_TOOLS)
    assert "run_python" not in run_ledger._measuring_actions()
    assert {"test_precedence", "transform_data"} <= run_ledger._measuring_actions()


# ----------------------------------------------------------- the forecast gate
def _prof(name, values, dtype, distinct=None, rows=None):
    values = [str(v) for v in values]
    return {"fileName": "f.csv", "rowCount": rows if rows is not None else len(values),
            "columnCount": 2,
            "columns": [
                {"name": name, "type": dtype, "sampleValues": values[:10],
                 "distinctCount": distinct if distinct is not None else len(set(values))},
                {"name": "sales", "type": "numeric", "sampleValues": ["1", "2", "3"],
                 "distinctCount": 9},
            ]}


ORDER_CASES = [
    ("iso daily typed as text", "when",
     [f"2024-{m:02d}-{d:02d}" for m in range(1, 13) for d in range(1, 29)], "text", True),
    ("iso monthly typed as text", "month",
     [f"2024-{m:02d}" for m in range(1, 13)], "text", True),
    ("yyyymm integer keys", "period_id", [202401 + i for i in range(12)], "numeric", True),
    ("yyyymmdd integer keys", "d", [20240101 + i for i in range(28)], "numeric", True),
    ("slash-separated daily", "when",
     [f"{d:02d}/01/2024" for d in range(1, 29)], "text", True),
    ("year-first quarters", "period",
     [f"{y} Q{q}" for y in range(2020, 2024) for q in range(1, 5)], "text", True),
    ("a row identifier", "order_id", list(range(1000, 1400)), "numeric", False),
    ("free text", "tier", ["starter", "growth", "enterprise"], "text", False),
]


@pytest.mark.parametrize("label,name,values,dtype,expected", ORDER_CASES,
                         ids=[c[0] for c in ORDER_CASES])
def test_the_time_axis_is_whatever_the_canonical_detector_says_it_is(
        label, name, values, dtype, expected):
    """`order_columns` had an id-guard of its own that stripped `-` and `+`
    before `isdigit()`, so `2024-01-01` and `2024-01` read as all-digits — and a
    real time series normally DOES have one row per date. Three whole families
    of dated column were therefore thrown away as identifiers, and whether a
    date was detected depended on its separator.

    `data_engine.order_key` already carries the plausibility ranges that guard
    said it existed to provide, and it gets every row here right.
    """
    from app.engines.context_engine import order_columns

    found = [o.name for o in order_columns(_prof(name, values, dtype))]
    assert (name in found) is expected, (label, found)


def test_a_bare_four_digit_number_that_is_unique_per_row_is_still_an_id():
    """The ONE guard that survives, and only for the genuinely ambiguous case: a
    four-digit number is both a year and a perfectly good identifier. A year
    repeats across rows; an id does not."""
    from app.engines.context_engine import order_columns

    assert order_columns(_prof("fy", ["2019", "2020", "2021"], "int64",
                               distinct=400, rows=400)) == []
    assert [o.name for o in order_columns(
        _prof("fy", ["2019", "2020", "2021"], "int64", distinct=6, rows=400))] == ["fy"]
