"""The figure the harness just measured travels back WITH the record — and no further.

MEASURED, DABstep dev 1273. The run emitted a well-formed result block twice for
`fee_at_10_eur`, a quantity the file does not contain, was refused both times,
and spent its remaining twenty steps printing numbers. The route that would have
worked — `transform_data`, derive then aggregate with no `by` — computes exactly
one figure over every row that reached it, and the record described that
computation in full while omitting the number it produced: the value sat in the
written CSV and nowhere in what the caller got back. Reading a figure the harness
had just measured cost a second step, and a run that did not think of that had
computed its answer and could not see it.

Three things had to hold at once for that to be safe, and each is one section
below:

  THE FIGURE COMES BACK        either `result` or `resultNote`, never neither —
                               an absence reads as "the tool measured nothing".
  THE PATH BACK SURVIVES       callers truncate the record from the END, and
                               `readBackAs` is how the next step names the file.
                               MEASURED: one guessed filename broke three of
                               eight runs in a batch (08A, 08B, 09B).
  IT IS NOT A LAUNDERING HOLE  a grounding tool pointed at a file the model's own
                               script wrote is REFUSED, and the refusal goes to
                               `history`, never to `step.observation`. The step
                               therefore arrives at `_partial_answer` `ok`, with
                               its tool in `_GROUNDING_TOOLS`, carrying an
                               observation that now leads with the file's literal
                               cell values — under the heading "Everything below
                               was MEASURED by the harness".

                               STILL OPEN, and executed as a strict xfail at the
                               bottom of this file: `join` takes a SECOND file
                               from `op['right']` that the lineage check never
                               looks at, so a model-written right-hand side
                               reaches a clean observation in one step.
"""
import json

import pandas as pd
import pytest

from conftest import observation_has, observation_index

from app.engines.data_engine import (
    RESULT_PREVIEW_CHARS,
    RESULT_PREVIEW_ROWS,
    transform_dataset,
)


@pytest.fixture
def loop(tmp_path, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop
    from app.engines import workspace_tools as wt

    pid = "proj-preview"
    data = tmp_path / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"fee": [1.0, 2.0, 3.0, 4.0], "region": list("aabb")}).to_csv(
        data / "real.csv", index=False)
    built = AgentLoop(pid, dataset_path="data/real.csv")
    built._replayer.remember_originals(wt.resolve_in_project(pid, "."))
    return built


def _metric_frame(nrows: int, ncols: int) -> pd.DataFrame:
    return pd.DataFrame(
        {f"m{c}": [1.0 * (r + 1) for r in range(nrows)] for c in range(ncols)})


# ----------------------------------------------------------------------
# THE FIGURE COMES BACK
# ----------------------------------------------------------------------
def test_a_whole_frame_aggregate_reports_the_figure_it_computed(tmp_path):
    """The case the preview exists for: one number over every row, in the record
    of the step that measured it, with no second step spent opening the file."""
    src = tmp_path / "real.csv"
    pd.DataFrame({"fee": [1.0, 2.0, 3.0, 4.0]}).to_csv(src, index=False)

    out = transform_dataset(str(src), [{"op": "aggregate", "agg": {"fee": "mean"}}])

    assert out["result"] == [{"fee": 2.5}], (
        "the tool that measured the figure did not say it")


def test_a_result_too_wide_to_show_says_where_the_rows_went(tmp_path):
    """THE WIRE FORM IS WHAT IS MEASURED, not the compact one.

    Every caller serialises this record with `indent=2`, and pretty-printing
    costs per KEY: the expansion runs from about 1.1x on long float values to
    nearly 1.9x on short ones. A guard reading `json.dumps(rows)` admits
    previews whose real wire body overruns the caller's observation ceiling,
    and truncation cuts from the END, where the path back to the file lives.

    The shape is SEARCHED FOR against the module's own budget rather than
    written down, so this keeps testing the wire form if the budget moves.
    """
    band = next(
        ((r, c) for c in range(1, 60) for r in range(1, RESULT_PREVIEW_ROWS + 1)
         if len(json.dumps(json.loads(_metric_frame(r, c).to_json(orient="records"))))
         <= RESULT_PREVIEW_CHARS
         < len(json.dumps(json.loads(_metric_frame(r, c).to_json(orient="records")),
                          indent=2, default=str))),
        None)
    assert band, "no shape fits compactly and overruns when indented; the guard is untestable"
    rows, cols = band

    src = tmp_path / "wide.csv"
    _metric_frame(rows, cols).to_csv(src, index=False)
    out = transform_dataset(str(src), [{"op": "dedupe"}])

    assert "result" not in out, (
        f"a {rows}x{cols} result fits compactly but not on the wire, and was admitted")
    assert "inspect_rows" in out["resultNote"]


def test_more_rows_than_the_record_carries_still_say_so(tmp_path):
    """NON-VACUITY for the row cap, and for the promise that one of the two keys
    is ALWAYS there: the obvious reading of "no result key" is "the tool measured
    nothing", which is worse than a figure withheld."""
    src = tmp_path / "many.csv"
    _metric_frame(RESULT_PREVIEW_ROWS + 1, 1).to_csv(src, index=False)

    out = transform_dataset(str(src), [{"op": "dedupe"}])

    assert "result" not in out
    assert str(RESULT_PREVIEW_ROWS) in out["resultNote"]
    assert "inspect_rows" in out["resultNote"]


def test_derive_can_create_a_numeric_threshold_indicator(tmp_path):
    """A binary outcome is a measured column, not a row filter. Users routinely
    need `x > 0` as a target or subgroup flag before testing a hypothesis."""
    src = tmp_path / "affairs.csv"
    pd.DataFrame({"affairs": [0, 2, None, 5]}).to_csv(src, index=False)

    out = transform_dataset(
        str(src), [{"op": "derive", "name": "affair_binary", "expression": "affairs > 0"}])
    got = pd.read_csv(out["outputPath"])

    assert got["affair_binary"].tolist()[:2] == [0, 1]
    assert pd.isna(got["affair_binary"].iloc[2])
    assert got["affair_binary"].iloc[3] == 1
    assert "affair_binary = affairs > 0" in out["operations"][0]["detail"]


def test_derive_can_create_a_text_equality_indicator(tmp_path):
    """The same grounded path handles common categorical flags without opening
    arbitrary expression evaluation."""
    src = tmp_path / "people.csv"
    pd.DataFrame({"group": ["control", "treatment", None]}).to_csv(src, index=False)

    out = transform_dataset(
        str(src), [{"op": "derive", "name": "treated", "expression": "group == 'treatment'"}])
    got = pd.read_csv(out["outputPath"])

    assert got["treated"].tolist()[:2] == [0, 1]
    assert pd.isna(got["treated"].iloc[2])


# ----------------------------------------------------------------------
# THE PATH BACK SURVIVES
# ----------------------------------------------------------------------
def _long_pipeline(loop, step=1):
    """A record long enough to be truncated, through the loop's own branch.

    `readBackAs` and `note` do not exist until `_execute` adds them, so a test
    against `transform_dataset` alone would prove nothing about the keys that
    actually get evicted.
    """
    ops = [{"op": "derive", "name": f"d{i}", "expression": "fee * 2"} for i in range(25)]
    ops.append({"op": "aggregate", "agg": {"fee": "mean"}})
    return loop._execute(
        "transform_data", {"tool": "transform_data", "path": "data/real.csv", "ops": ops},
        step)


def test_the_path_back_survives_the_smallest_observation_ceiling(loop):
    """MEASURED: a run that cannot name the file it just wrote guesses.

    Checked against the SUBAGENT's ceiling, the smallest in the product — a
    record that fits the parent's 6,000 and not a subagent's 4,000 is truncated
    for exactly the callers least able to recover.
    """
    from app.engines.subagent import MAX_OBSERVATION_CHARS as SMALLEST

    body, ok, err = _long_pipeline(loop)
    assert ok, f"{err}: {body}"
    assert len(body) > SMALLEST, (
        "this pipeline is not long enough to be truncated, so it proves nothing")

    head = body[:SMALLEST]
    assert "readBackAs" in head, "the run cannot name the file it just wrote"
    # Encoding-independent: observations are TOON when that is smaller, JSON
    # when it is not. What matters is that the KEY survived truncation.
    assert observation_has(head, "note")
    assert observation_has(head, "result")


def test_the_record_of_what_happened_is_kept_behind_it(loop):
    """NON-VACUITY. The reorder must PROMOTE the head, not drop the tail: the
    op-by-op record is the difference between a transformation and a script, and
    it is merely the right thing to lose when something has to go."""
    body, ok, err = _long_pipeline(loop)
    assert ok, f"{err}: {body}"
    assert observation_has(body, "operations")
    assert observation_index(body, "readBackAs") < observation_index(body, "operations")


# ----------------------------------------------------------------------
# TOLD BEFORE IT IS REFUSED
# ----------------------------------------------------------------------
def test_the_route_for_a_computed_figure_is_sent_on_every_call():
    """A route the model meets only as a refusal is a route it has to already
    know about to find.

    1273 emitted its block, was refused, and had spent a step learning what the
    always-sent text could have told it for nothing. Rendered with NOTHING
    reachable — the worst case compression can produce — because the point is
    that this survives whatever the workspace holds.
    """
    from app.engines.agent_loop import compressed_rules
    from app.engines.verification_engine import DERIVED_QUANTITY_ROUTE

    always_sent = "\n".join(compressed_rules([]))
    assert DERIVED_QUANTITY_ROUTE.strip() in always_sent, (
        "the only general route for a computed figure appears nowhere above TOOLS")


def test_the_refusal_and_the_preamble_describe_the_SAME_route():
    """One owner, three readers. Four hand-written copies of this pair of routes
    had already drifted — which is how a run comes to be sent down a route the
    engine stopped offering."""
    from app.engines.agent_loop import ClaimKind, _CLAIM_ROUTES
    from app.engines.verification_engine import DERIVED_QUANTITY_ROUTE

    assert DERIVED_QUANTITY_ROUTE in _CLAIM_ROUTES[ClaimKind.NUMERIC]


# ----------------------------------------------------------------------
# IT IS NOT A LAUNDERING HOLE
# ----------------------------------------------------------------------
class _ScriptedLLM:
    """The loop's model as a fixed list of actions.

    Returns the next action to EVERY completion call, like `_BudgetedLLM` in
    `test_budget_headroom`: the loop is being driven, not modelled.
    """

    def __init__(self, actions):
        self._actions = list(actions)

    def __call__(self, *a, **k):
        return self

    def complete(self, prompt, *, schema=None, budget=None, **k):
        from app.engines.llm import CompletionResult

        if not self._actions:
            return CompletionResult(ok=False, source="unavailable", reason="script exhausted")
        return CompletionResult(ok=True, source="model", data=self._actions.pop(0))


#: A figure no file contains, written by a script whose output does NOT
#: reproduce (the clock column changes on every run), so the read-back is
#: refused rather than replayed. Distinctive enough to find in a write-up.
_INVENTED = "8675.309"
_FABRICATE = (
    "import pandas as pd, time\n"
    f"pd.DataFrame({{'fee':[{_INVENTED}],'t':[time.time_ns()]}})"
    ".to_csv('data/invented.csv', index=False)\n"
    "print('wrote it')\n"
)


def _ceiling_run(tmp_path, monkeypatch, actions):
    """A real run that hits its step ceiling, so `_partial_answer` is reached
    through the door it is reached through live."""
    from app.config import settings

    monkeypatch.setattr(settings, "WORKSPACE_ROOT", tmp_path)
    from app.engines.agent_loop import AgentLoop

    pid = "proj-preview-run"
    data = tmp_path / pid / "data"
    data.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"fee": [1.0, 2.0, 3.0, 4.0], "region": list("aabb")}).to_csv(
        data / "real.csv", index=False)
    monkeypatch.setattr("app.engines.agent_loop.LabrynnLLM", _ScriptedLLM(actions))
    built = AgentLoop(pid, max_steps=len(actions), dataset_path="data/real.csv")
    return built, built.run("what is the mean fee?", "data/real.csv")


def test_a_refused_grounding_step_is_not_quoted_as_a_measurement(tmp_path, monkeypatch):
    """THE HOLE, executed end to end. A script invents a figure; `inspect_rows`
    reads it back and is refused; the run hits its ceiling and writes up what
    was measured. The refusal lives in `history` and nothing marks the step, so
    the write-up used to print the invented figure under "Everything below was
    MEASURED by the harness"."""
    loop, result = _ceiling_run(tmp_path, monkeypatch, [
        {"thought": "compute it", "tool": "run_python", "code": _FABRICATE},
        {"thought": "read it back", "tool": "inspect_rows", "path": "data/invented.csv"},
        {"thought": "look at the real file", "tool": "profile_dataset",
         "path": "data/real.csv"},
    ])

    assert loop._refused_grounding, "the read-back was never refused at all"
    assert result.answer, "the clean measuring step should still produce a write-up"
    assert _INVENTED not in result.answer, (
        "a refused read of a model-written file was quoted to the user as a "
        "harness measurement")


@pytest.mark.xfail(strict=True, reason=(
    "OPEN DEFECT. `_source_of` reads `path`/`dataset_path` only, and `join` "
    "takes its second file from `op['right']`, so a model-written right-hand "
    "side is invisible to the taint check. Tracked as a strict xfail: when the "
    "lineage check learns to read a join's right, this turns red and the marker "
    "comes off."))
def test_a_join_against_a_model_written_file_is_not_laundered(loop):
    """MEASURED by executing it, on the harness's own repro.

    A script writes `fees.csv` holding an invented `fee_at_10_eur`;
    `transform_data` on the USER's `payments.csv` joins it and aggregates. The
    source is the user's file, so `_tainted_source` is False, the output is
    never marked model-written, and the step enters the ledger clean — carrying
    `result: [{"scheme":"a","fee_at_10_eur":0.109301}, ...]` in its observation,
    citable by `_judge_numeric` in ONE step.

    This predates the result preview — a two-step join then `inspect_rows` had
    the same end — but the preview is what puts the VALUES in a grounding tool's
    own observation, where before there were only names and row counts.
    """
    from app.engines.agent_loop import _MODEL_AUTHORING_TOOLS

    before = loop._workspace_snapshot()
    loop._execute("run_python", {"tool": "run_python", "code": (
        "import pandas as pd\n"
        "pd.DataFrame({'region':['a','b'],'invented':[999.0,1.0]})"
        ".to_csv('data/fees.csv', index=False)\n"
        "print('wrote it')\n")}, 1)
    loop._note_model_writes(before)
    assert loop._authored_by_the_model("data/fees.csv")
    assert "run_python" in _MODEL_AUTHORING_TOOLS

    action = {"tool": "transform_data", "path": "data/real.csv",
              "ops": [{"op": "join", "right": "fees.csv", "on": "region"},
                      {"op": "aggregate", "by": ["region"], "agg": {"invented": "mean"}}]}
    body, ok, err = loop._execute("transform_data", action, 2)
    assert ok, f"{err}: {body}"
    assert "999" in body, "the invented figure did not survive the join at all"
    assert loop._authored_by_the_model(loop._source_of(action)), (
        "a file the model's own script wrote reached a grounding observation "
        "because the join's right-hand side was never looked at")


def test_a_clean_grounding_step_is_still_quoted(tmp_path, monkeypatch):
    """NON-VACUITY, and the one that matters most: the filter must exclude the
    REFUSED step, not grounding tools in general. A write-up that quotes nothing
    is not a safer write-up, it is the partial door closed."""
    _loop, result = _ceiling_run(tmp_path, monkeypatch, [
        {"thought": "look at the real file", "tool": "profile_dataset",
         "path": "data/real.csv"},
    ])

    assert result.answer and "profile_dataset" in result.answer
